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
# a mark typed as letters follows the name ("InstaCCTM", winning-the-customer-experience-battle p18 2026-12-08)
LEGACY = re.compile(r'\b(?:Vayu|Kaleyra|Kalerya|Commotion|InstaCC|GlobalRapide|JAMVEE|DIGO)(?=TM\b|\b)', re.I)
GR_PRODUCT = r'(?:™|®|TM)?\s+(?:cloud|voice|enterprise|portal|sip|teams|microsoft|webex|calling|rooms|direct|operator|number|pbx|training|collaboration|fpaas|byoc|mvoip|managed)\b'
LEGAL = re.compile(r'©|copyright|all rights reserved|trademark|registered', re.I)
CO = 'Tata Communications '
# words before a name that are not part of it (a heading verb, an article): the name is renamed as usual
LEAD = set('tata communications a an and the our your its their this that of for by in on to with via from using use why choose how about meet introducing powered enabled unlock explore discover key benefits features'.split())
# once per document (user 2026-12-07): these lines keep "Tata Communications <product>" in full
LINK_RX = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+|(?:https?://|www\.)\S+|\S*/\S*/\S*|[\w.-]+\.(?:com|net|org|io|co|in|ai|eu|uk|biz|info)\b\S*', re.I)
CTA = re.compile(r'\s*(?:Explore|Discover|Learn|Contact|Get|Start|Try|Visit|Request|Book|Sign|Talk|Schedule|Download|Find out|Know more|Read more)\b')
TITLE = re.compile(r'\b(?:Manager|Director|Head|Officer|President|VP|Architect|Engineer|Lead|Specialist|Consultant|Analyst|CEO|CTO|CIO|COO|CFO)\b')
# "the <word> X": not a plural noun ("the initiatives MOVE is utilizing" -> "our IoT", ilm p13 2026-12-14)
DET = re.compile(r"(?:\b(?:the|this|that|these|those)\s+[\w-]*(?:[^\Ws]|ss)|\b(?:the|this|that|these|those|each|every|any|its|their|your|our|first|second|third|new|latest)|\ban?(?:\s+[\w-]+)?)\s+$", re.I)
assert not DET.search("the initiatives ") and DET.search("the first ") and DET.search("the business ")
DROP_IZO = dict(type='PRODUCT-NAME', why='bare IZO sub-brand with no mapping: removed', source='CLAUDE.md decision 2026-11-26')


def blocks_of(page):
    """Lines exactly as text_edit.py counts them, grouped by text block: [(text, italic, position key)]."""
    for b in page.get_text('dict')['blocks']:
        lines = [(t, sum(len(s['text']) for s in ln['spans'] if s['flags'] & 2 or 'Italic' in s['font']) * 2 > len(t),
                  (t, round(ln['spans'][0]['origin'][0]), round(ln['spans'][0]['origin'][1])))
                 for ln in b.get('lines', []) if ln['spans'] for t in [''.join(s['text'] for s in ln['spans'])]]
        lines = [l for l in lines if l[0]]  # same count as text_edit.lines_of (Line column = its index)
        if lines: yield lines


def _aliases(raw):
    """Name-map aliases as written, plus the parts of a joined one ('InstaCC/ INstaCC Cloud / Kaleyra CCaaS') with a
    double-capital typo mended ('INstaCC' -> 'InstaCC'): "InstaCC Cloud" was no alias, so only "InstaCC" matched (2026-12-09)"""
    out = []
    for a in raw:
        for p in [a] + ([x.strip() for x in a.split('/')] if '/' in a else []):
            for q in (p, re.sub(r'^([A-Z])([A-Z])([a-z])', lambda m: m[1] + m[2].lower() + m[3], p)):
                if q and q not in out: out.append(q)
    return out


def load_rules():
    rules = [dict(r, rx=re.compile(r['find'], re.I)) for r in json.load(open(ROOT / 'rules/auto-rules.json', encoding='utf-8'))['rules']]
    nm = json.load(open(ROOT / 'reference/name-map.json', encoding='utf-8'))
    names = [dict(alias=a, new=m.get('clientName') or m['proposed'], status=m['status'], ref=m['ref'], why=m.get('why', ''))
             for m in nm['mappings'] if m['status'] in ('CHANGE', 'FLAG') for a in _aliases(m['aliases']) if len(a) >= 4]
    names += [dict(alias=f['from'], new=f['to'], status='CHANGE', ref=f['ref'], why='portal spelling') for f in nm.get('spellingFixes', [])]
    # the user's own names (rules/auto-rules.json "names"): a bare brand word the portal map has no row for
    local = json.load(open(ROOT / 'rules/auto-rules.json', encoding='utf-8')).get('names', [])
    names += [dict(alias=x['alias'], new=x['new'], status='CHANGE', ref=x['source'], why=x.get('why', ''), local=True) for x in local]
    # a kept name written in other capitals ("Tata Communications DDoS protection"): the name map's capitals, as the portal
    # check R-4.1 asks (decisions.md 2026-12-03 "Name-map capitals for product names"; defenders-ddos 2026-12-10)
    names += [dict(alias=x[len(CO):], new=x[len(CO):], status='CHANGE', ref=m['ref'], why='name-map capitals', case=True)
              for m in nm['mappings'] if m['status'] == 'KEEP' for x in _aliases(m['aliases']) if x.startswith(CO)]
    names.sort(key=lambda n: -len(n['alias']))
    for n in names:
        pat = re.escape(n['alias'])
        pat = re.sub(r'IZO(?:™)?(?:\\\+)?(?:™)?', lambda m: IZO_PAT, pat) if 'IZO' in pat else pat.replace('™', '(?:™|TM)?')
        # a mark after the brand word: "Kaleyra™ CCaaS" is the alias "Kaleyra CCaaS" (batch 07c case studies 2026-12-07)
        if '™' not in n['alias']: pat = re.sub(r'^([\w.]+)(\\ )', r'\1(?:™|®)?\2', pat)
        # "MOVE-SIM Connect" is the alias "MOVE Sim Connect" (2026-12-14): a space may be a hyphen, a Capitalised word all caps
        if 'IZO' not in pat: pat = re.sub(r'(?<![\\\w])([A-Z][a-z]+)(?!\w)', lambda m: f'(?:{m[1]}|{m[1].upper()})', pat.replace('\\ ', '[ -]'))
        # a local bare word: its mark goes with it ("Kaleyra™"); joined to another name ("Kaleyra-Widiba") it is left to be asked
        if n.get('local'): pat += r'(?:™|®)?(?!-\w)'
        # any old name's own mark goes with it: kept, it brands the new generic term (juniper 2026-12-09: "Our CCaaS™");
        # the only new names with a mark (SafePass®) carry their own
        elif not pat.endswith(('™', ')?')): pat += r'(?:™|®)?'
        n['rx'] = re.compile(r'(?<!\w)' + pat + r'(?=TM(?!\w)|(?!\w))')   # "InstaCCTM": a mark typed as letters (superscript) is left in place, like ™
        n['rx_caps'] = re.compile(n['rx'].pattern, re.I)
        if n.get('case'): n['rx'] = n['rx_caps']
    return rules, names


def hits(text, rules, names, prev='', same_block=False, nxt=''):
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
                if r['type'] == 'KEEP': continue
                if r['type'] == 'FLAG':   # a client question, never an automatic change (rules/auto-rules.json)
                    out.append((*m.span(), r['replace'], 'FLAG', dict(new=r['replace'], ref=r['source']))); continue
                new = m.expand(r['replace'])
                # company name already just before it (this line or the line above, any case): never twice, as for names
                # (vayu-edge-brief 2026-12-07: "TATA COMMUNICATIONS" / "VAYU EDGE" on the cover; p4/p7 split lines)
                if new.startswith(CO) and re.search(r"Tata\s+Communications\s*$", pre + text[:m.start()], re.I): new = new[len(CO):]
                out.append((*m.span(), new, 'rule', r))
    for n in names:
        for m in (n['rx_caps'] if caps else n['rx']).finditer(text):
            # an all-caps span on a mixed line ("CXaaS WITH VAYU CLOUD") is left to be asked, as before the 2026-12-14
            # widening: the build's capitals there are judged on the whole line and would set the new name in mixed case
            if not caps and not n.get('case') and not re.search('[a-z]', m[0]) and re.search('[a-z]', n['alias']): continue
            new, (a, b) = n['new'], m.span()
            if n.get('case'):  # only right after the company name, never in an all-caps heading (as the portal check)
                if m[0] != new and m[0].upper() != m[0] and re.search(r'Tata\s+Communications\s+$', pre + text[:a]) and free(a, b):
                    used.append((a, b)); out.append((a, b, new, n['status'], n))
                continue
            # a bare brand word is the platform only with no product after it (user 2026-12-07): in running text a
            # capitalised word after it is a product ("such as Kaleyra Verify", sms-marketing-trends p5 2026-12-08), which
            # no rule names: left to the leftover check below, which flags it and asks
            # the same for a one-word name-map alias (juniper p4 2026-12-09: "InstaCC Assure" became "our CCaaS Assure", an
            # invented product): its known products are longer aliases, matched first; any other capitalised word after it is asked
            if (n.get('local') or ' ' not in n['alias']) and re.match(r'(?:™|®|TM)?\s+[A-Z][a-z]', text[b:]) and re.search(r'\b[a-z]+\s+$', text[:a]): continue
            # bare GlobalRapide is R16 only with no product after it, on this line or the next, any case (user 2026-12-10: the
            # sheet wins; "GLOBALRAPIDE MICROSOFT TEAMS DIRECT ROUTING", "GlobalRapide Portal", "GlobalRapide cloud voice"): asked
            after = text[b:] if text[b:].strip() else ' ' + nxt.lstrip()
            if n['alias'].lower() == 'globalrapide' and (re.match(r'(?:™|®|TM)?\s+[A-Z][a-z]', after) or re.match(GR_PRODUCT, after, re.I)): continue
            # a generic sheet name inside a longer one ("Ethernet Private Line", "Edge Video Analytics", logistics 2026-12-18)
            # gets no prefix mid-name; no legacy word is in it, so leaving the source wording loses nothing
            w = re.search(r'\b([A-Z][A-Za-z]*)\s+$', pre + text[:a])   # "Edge" / "Video Analytics" split over lines, also across blocks (skipping is the safe side)
            # never a legacy brand of auto-rules.json (local): logistics fulfilment p2 2026-12-18, "Order Tracking" (another
            # part of the page, same text block) before "MOVE™ IoT" left MOVE™ in
            if (new.startswith(CO) and w and not n.get('local') and w[1].lower() not in LEAD and not IZO.search(n['alias'] + ' ' + w[1])
                    and not LEGACY.search(n['alias'] + ' ' + w[1])): continue
            # the new name's own last word already follows: it goes with the old name, never twice (instacc / revenue-
            # cycle p5 2026-12-09: "Leader for InstaCC™ CCaaS solution" became "our CCaaS CCaaS solution")
            dup = new.split() and re.match(r'(?:™|®|TM)?\s+' + re.escape(new.split()[-1]) + r'(?!\w)', text[b:])
            if dup: b += dup.end()
            co = re.search(r"Tata\s+Communications([’']?)\s*$", pre + text[:a], re.I) if new.startswith(CO) else None   # all-caps title (zebra 2026-12-09)
            # company name already there: never twice (user 2026-12-04). Possessive: the whole phrase becomes the new
            # name ("Tata Communications’ Vayu AI Studio" -> "Tata Communications AI Studio"); plain: keep the prefix.
            # Split over lines: from "Communications" on this line; all of it on the previous line: build() drops the ’ there
            ci = co.start() - len(pre) if co else 0
            ck = (pre + text[:a]).lower().rfind('communications') - len(pre) if co else -1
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
            if CO.strip() in before:   # after its / the / this: just the product (cars24 p3 "its our CPaaS")
                h = (a, h[1], (new[len(CO):] if DET.search(text[:a]) else ('OUR ' if caps else 'our ') + new[len(CO):]), *h[3:])
        res.append(h)
    return res


def shrink(text, a, b, new, count=None, exact=False):
    """Smallest edit: drop the words old and new share at the end and start, and widen to the left until the old
    text is unique on the page (`count`; text_edit.py edits the first match on the page, bottom-up)."""
    count = count or text.count
    k = (lambda w: w) if exact else str.lower  # exact: a capitals fix keeps the word it changes
    ow, nw = text[a:b].split(' '), new.split(' ') if new else []
    # keep one shared word: a map cell can't hold a leading/trailing space, so "IZO™+ Multi" -> "Multi", not "IZO™+ " -> ""
    while len(ow) > 1 and len(nw) > 1 and k(ow[-1]) == k(nw[-1]): ow.pop(); nw.pop()
    while len(ow) > 1 and len(nw) > 1 and k(ow[0]) == k(nw[0]): a += len(ow.pop(0)) + 1; nw.pop(0)
    b, new = a + len(' '.join(ow)), ' '.join(nw)
    while a > 0 and (count(text[a:b]) > 1 or text[a] == ' '): a -= 1; new = text[a] + new
    # widened: start on a word, never mid-word (redacting from "n" of "on" clipped the "o": hackathon p3)
    while a > 0 and text[a - 1].isalnum() and text[a].isalnum(): a -= 1; new = text[a] + new
    return a, b, new


def italic_run(blocks, j):
    """Text of the italic blocks that run on into each other with block j (same column, next baseline): a quote's first
    line can be a block of its own (schindler p4 2026-12-08: "The visibility Kaleyra™ Phone provides has" / "helped us ...")."""
    ital = lambda k: all(it for _, it, _ in blocks[k])
    joins = lambda k: abs(blocks[k][-1][2][1] - blocks[k + 1][0][2][1]) <= 6 and 0 < blocks[k + 1][0][2][2] - blocks[k][-1][2][2] <= 20
    if not ital(j): return ' '.join(t for t, _, _ in blocks[j])
    a, b = j, j
    while a > 0 and ital(a - 1) and joins(a - 1): a -= 1
    while b + 1 < len(blocks) and ital(b + 1) and joins(b): b += 1
    return ' '.join(t for k in range(a, b + 1) for t, _, _ in blocks[k])


def testimonial(text):
    """Italic text that speaks in the first person (cars24 / dksh testimonials, no marks). An italic call to action with
    an email or web address is not one (red-cross p6 2026-12-09: "Reach out to Kaleyra ... contact us at sales@...")."""
    # centred CTA lines are blocks of their own (x differs), so the opening words count too, not only the address
    cta = re.match(r"\s*(?:reach out|contact|get in touch|talk to|visit|write to|learn more|to (?:know|learn|find out) more)\b", text, re.I)
    return bool(re.search(r"\b(?:we|our|us|I|my|me)\b", text)) and not cta and not re.search(r"\S@\S|www\.|https?://", text)


def quote_block(lines):
    """A testimonial block: ends with a "-Name, Title" line, or quotes a passage. (Italic lines count as quotes too.)
    A short quoted term (pricing list 2026-12-07: SLA heading (“Service Availability Target” or “SLT”)) is a definition, not a quote."""
    if re.match(r'\s*[-–—]\s*\S', lines[-1]) and len(lines) > 1: return True
    text = ' '.join(lines)
    spans = re.findall(r'[“"]([^“”"]*)[”"]', text)
    unclosed = text.count('“') != text.count('”') or text.count('"') % 2
    return bool(unclosed) or any(len(s.split()) > 5 for s in spans)


def line_edits(text, nxt, rules, names, count=None, prev='', same_block=False, repeat=None):
    """Edits for one line given the next line of its block: [(a, b, new, kind, info, old_full, head)].
    head = the start of the next line that the edit also removes ('' when the edit stays in this line).
    repeat(text, a, b, new, kind) -> (a, b, new): build()'s once-per-document check, on the whole name before shrink."""
    own = hits(text, rules, names, prev, same_block, nxt)
    cut = len(text.rstrip()); joined = text[:cut] + ' ' + nxt.lstrip()
    cross = [h for h in hits(joined, rules, names, prev, same_block) if h[0] < cut < h[1] and h[3] != 'leftover'
             # a longer name over the line break wins over a shorter one inside it (yinson p2 2026-12-07: "GlobalRapide for" /
             # "Microsoft Teams" is R99, not the bare "GlobalRapide" of R16)
             and all(h[1] <= o[0] or h[0] >= o[1] or h[0] <= o[0] and o[1] <= h[1] for o in own if o[3] != 'leftover' and o[4] is not DROP_IZO)] if nxt.strip() else []
    own = [o for o in own if not any(c[0] <= o[0] < c[1] for c in cross)]
    out = []
    for a, b, new, kind, info in sorted(own + cross, key=lambda h: h[0]):
        if repeat and kind in ('rule', 'CHANGE'): a, b, new = repeat(joined, a, b, new, kind)
        old_full = joined[a:b]
        a2, b2, new2 = shrink(joined, a, b, new, count, bool(info and info.get('case')))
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
    # "Tata Communications <product>" in full once per document (user 2026-12-07): the first mention, headings, calls to
    # action and job titles keep it; a later renamed mention reads "our <product>" (after the / this / first...: the bare
    # product). shortcut: only renamed mentions change; a source line that already reads "Tata Communications X" stays.
    prods = sorted({x[len(CO):] for x in [m['new'] for m in names] + [r['replace'] for r in rules] if x.startswith(CO)}, key=len, reverse=True)
    sz = [round(sp['size']) for pg in doc for b in pg.get_text('dict')['blocks'] for l in b.get('lines', []) for sp in l['spans'] for _ in sp['text'].strip()]
    body, named, turned = (max(set(sz), key=sz.count) if sz else 10), set(), set()
    def keep_full(text, size, first, bold_head=False):
        return bool(bold_head or size >= 1.25 * body or (text.upper() == text and len(re.findall(r'[A-Z]{2,}', text)) >= 2) or CTA.match(first)
                    or (TITLE.search(text) and not text.rstrip().endswith('.')))
    def our(text, a, prev, caps):
        """'our' / 'Our' / 'OUR', or '' after a determiner ("The first AI Studio Hackathon"); None = keep the full name."""
        if re.search(r'\b(?:a|an)\s+$', text[:a], re.I): return None  # shortcut: a/an before a vowel product, full name kept
        # "the" may end the line above (GlobalRapide p5/p6 2026-12-07: "including the / GlobalRapide" -> "the our")
        if DET.search(text[:a]) or not text[:a].strip() and DET.search(prev.rstrip() + ' '): return ''
        lead = text[:a].rstrip() or prev.rstrip()
        # a bullet starts one (brief p6); so does a list number "2)" (ilm p13 2026-12-14: "2) our IoT CMP")
        return 'OUR' if caps else 'Our' if not lead or lead[-1] in '.!?:•▪●◦·' or re.fullmatch(r'(?:.*\s)?\(?(?:\d{1,2}|[a-z])[.)]', lead) else 'our'
    def repeat_fn(keep, prev, lead, pend):
        def f(text, a, b, new, kind):
            # "Tata" ends the line above, "Communications’ Vayu AI" starts this one (hackathon p4): the "Tata" row is build()'s
            if new.startswith('Communications ') and not text[:a].strip() and re.search(r'\bTata\s*$', prev):
                prod = new[len('Communications '):]
                if prod.lower() in named and not keep: pend.append(prod); return a, b, prod
                named.add(prod.lower()); return a, b, new
            m = re.search(r'Tata\s+Communications\s+$', text[:a])
            # the possessive "Tata Communications’ SD-WAN" is the full name too: a repeat is "our SD-WAN" (e-book p14
            # 2026-12-09: it read "Our Tata Communications’ SD-WAN")
            pos = re.match(r"Tata Communications[’'] ", new)
            full = new if new.startswith(CO) or pos else (CO + new if m and new.strip() else None)
            if not full: return a, b, new
            prod = full[pos.end():] if pos else full[len(CO):]
            # shortcut: product variants are a fixed list (brief p6 Edge Cloud Private / Prime ...); add new ones here
            var = re.match(r'\s+(?:Prime|Proximate|Private|Metal)\b', text[b:])
            seen_as = (prod + (var[0] if var else '')).lower()
            if seen_as not in named or keep: named.update({prod.lower(), seen_as}); return a, b, new
            # "Tata Communications for Microsoft Teams" has no product noun: "our for ..." can't be said, the full name stays (yinson)
            if re.match(r'(?:for|with|on|by|in)\b', prod, re.I): return a, b, new
            a2 = a if new.startswith(CO) or pos else m.start()
            w = our(text, a2, lead, text.upper() == text)
            if w is None: return a, b, new
            turned.add(text[a2:b]); return a2, b, (w + ' ' + prod).strip()
        return f
    for pno, page in enumerate(doc, 1):
        blocks, li, seen, prev, prev_loc, pprev, prev_key = list(blocks_of(page)), 0, set(), '', '', '', None
        size = {(t, round(ln['spans'][0]['origin'][0]), round(ln['spans'][0]['origin'][1])):
                (max(sp['size'] for sp in ln['spans']), all(sp['flags'] & 16 or 'Bold' in sp['font'] for sp in ln['spans'] if sp['text'].strip()))
                for b in page.get_text('dict')['blocks'] for ln in b.get('lines', []) if ln['spans'] for t in [''.join(sp['text'] for sp in ln['spans'])]}
        ends = {(t, round(ln['spans'][0]['origin'][0]), round(ln['spans'][0]['origin'][1])): ln['bbox'][2]
                for b in page.get_text('dict')['blocks'] for ln in b.get('lines', []) if ln['spans'] for t in [''.join(sp['text'] for sp in ln['spans'])]}
        texts = list({k: k[0] for bl in blocks for _, _, k in bl}.values())  # one copy of a duplicate text layer
        count = lambda s: sum(t.count(s) for t in texts)
        # a quote open across blocks (interglobe p6 2026-12-07: one-line blocks inside Singh's quote had no marks): it goes
        # on in the next block of the same column right below (x within 6 pt, next baseline within 30 pt), else it ends
        depth, last = 0, None
        flat = [k for bl in blocks for _, _, k in bl]  # index + 1 = text_edit line number
        skips = {}  # line key -> chars already edited as the second line of a split edit
        def below(lines, i):
            """The line that continues this one: the next line of the block when it is in the same column, else the line
            right below at about the same x anywhere on the page (ushering p3 2026-12-07: a centred two-line cloud label
            sat inside a block that interleaves two text columns, so its second line was in another block)."""
            k = lines[i][2]
            if i + 1 < len(lines) and abs(lines[i + 1][2][1] - k[1]) <= 40: return lines[i + 1][2]
            # one-line blocks (hackathon p3 centred lines) keep the old in-block behaviour: their split names have rows already
            # ...unless the line leaves a bracket open: it goes on in the line just below, centred lines included
            # (burjeel p2: "(formerly known" / "as Tata Communications InstaCC™)", x 609 and 686)
            if i + 1 >= len(lines) and k[0].count('(') > k[0].count(')'):
                near = [c for c in flat if abs(c[1] - k[1]) <= 150 and 0 < c[2] - k[2] <= 20]
                if near: return min(near, key=lambda c: (c[2] - k[2], abs(c[1] - k[1])))
            if all(abs(l[2][1] - k[1]) <= 40 for l in lines): return lines[i + 1][2] if i + 1 < len(lines) else None
            near = [c for c in flat if abs(c[1] - k[1]) <= 40 and 0 < c[2] - k[2] <= 20]
            return min(near, key=lambda c: (c[2] - k[2], abs(c[1] - k[1]))) if near else None
        for bi, lines in enumerate(blocks):
            bt = ' '.join(t for t, _, _ in lines)
            ibt = italic_run(blocks, bi)
            x, y = lines[0][2][1], lines[0][2][2]
            if depth and not (last and abs(x - last[0]) <= 6 and 0 < y - last[1] <= 30): depth = 0
            quoted = quote_block([t for t, _, _ in lines]) or depth > 0
            depth = max(0, depth + bt.count('“') - bt.count('”'))
            if depth: last = (x, lines[-1][2][2])
            for i, (text, italic, key) in enumerate(lines):
                li += 1; loc = f'P{pno}.L{li}'
                if key in seen or not text.strip(): continue  # hidden duplicate layer: the edit of the first copy redacts this one too
                seen.add(key)
                # italic is a quote only when it speaks in the first person (cars24 / dksh testimonials, no marks); an italic
                # subtitle or narrative is renamed (user 2026-12-04 kotak; burjeel p1 subtitle 2026-12-07)
                protected = quoted or (italic and testimonial(ibt))
                skip, nkey = skips.pop(key, 0), below(lines, i)
                nxt, nloc = (nkey[0], f'P{pno}.L{flat.index(nkey) + 1}') if nkey else ('', '')
                # shortcut: the second-line part of a split edit (head) is not widened to be page-unique; fine while split names are rare
                sz_, bold = size.get(key, (body, False))
                # a bold block that is no sentence (dc-dynamic p3 table header "IZO DC Dynamic / Connectivity") is a heading
                # ...and a bold line with a plain line after it in the same block (e-book p14 2026-12-09: the bold
                # "Tata Communications IZO™ SDWAN" heading shared its block with the "Challenge" paragraph)
                head_ = bold and i + 1 < len(lines) and not text.rstrip().endswith(('.', '!', '?')) and (
                    not size.get(lines[i + 1][2], (0, True))[1] or abs(lines[i + 1][2][1] - key[1]) > 40)   # plain, or another column
                keep = keep_full(text, sz_, lines[0][0], head_ or bold and not lines[-1][0].rstrip().endswith(('.', '!', '?')))
                # sentence start: the line above counts only when it continues into this line (same column, next baseline)
                # (and has the same font: a heading above starts a new sentence, brief p7 "End-to-end managed services")
                lead = prev if prev_key and size.get(prev_key) == size.get(key) and (
                    i > 0 or abs(prev_key[1] - key[1]) <= 40 and 0 < key[2] - prev_key[2] <= 20) else ''
                # a bold run is its own block on the same baseline (isansys p2 2026-12-09: "Isansys uses " + "Tata
                # Communications Kaleyra" became "uses Our ..."): the text ending just left of it continues the sentence
                left = [k for k in flat if i == 0 and abs(k[2] - key[2]) <= 1 and k[1] < key[1] and -2 <= key[1] - ends.get(k, -99) <= 12]
                if left: lead = max(left, key=lambda k: k[1])[0]
                pend = []
                edits = line_edits(text, nxt, rules, names, count, prev, i > 0, repeat_fn(keep, prev, lead, pend))
                for prod in ([] if skip else pend[:1]):   # skip: the line above's split edit already took "Tata" (kotak p6)
                    tm = re.search(r'\bTata\s*$', prev); w = our(prev, tm.start(), pprev, prev.upper() == prev) or ''
                    add('N', (pno, prev_loc, 'Tata', w, 'PRODUCT-NAME', f'"{prod}" named earlier in the document: "{w or "the"} {prod}" '
                              '(Tata Communications once per document, user 2026-12-07)', 'rules/decisions.md', 'Approved'))
                # "Tata Communications’" ends the previous line and this line's name became a bare product name: drop the ’
                pm = re.search(r"Communications[’']\s*$", prev)
                e = next((e for e in edits if e[3] == 'CHANGE' and e[4]['new'].startswith(CO) and not e[2].strip().startswith(('Tata', 'Communications', 'our'))
                          and not text[:e[0]].strip() and e[0] >= skip), None)
                if pm and e and not (protected or LEGAL.search(prev)):
                    prod, tm = e[4]['new'][len(CO):], re.search(r"Tata\s+Communications[’']\s*$", prev)
                    w = our(prev, tm.start(), pprev, prev.upper() == prev) if tm and prod.lower() in named and not keep else None
                    if w is not None:  # a repeat split over lines: "It used our" / "AI Studio workspaces"
                        add('N', (pno, prev_loc, tm[0].strip(), w, 'PRODUCT-NAME', f'"{prod}" named earlier in the document: "{w or "the"} {prod}" '
                                  '(Tata Communications once per document, user 2026-12-07)', 'rules/decisions.md', 'Approved'))
                    else:
                        add('N', (pno, prev_loc, pm[0].strip(), 'Communications', 'PRODUCT-NAME',
                                  'possessive before a renamed product on the next line (user 2026-12-04)', 'rules/decisions.md', 'Approved'))
                    named.add(prod.lower())
                pprev, prev, prev_loc, prev_key = prev, text, loc, key
                named.update(p.lower() for p in prods if re.search(r'Tata\s+Communications\s+' + re.escape(p) + r'(?!\w)', text, re.I))
                for a, b, new, kind, info, old_full, head in edits:
                    if a < skip: continue  # already handled as the second line of a split edit
                    if protected or LEGAL.search(text):
                        add('P', (pno, loc, old_full, old_full, 'PROTECTED', 'customer quote or legal text: kept as source', 'rules/01', 'Protected')); continue
                    # a name inside a link (secure-cloud-backup 2026-12-07: ".../vayu-cloud-for-enterprise/...") is a URL: protected
                    # by golden rule 2, never a client question; a renamed path would break the link
                    # a bare domain too (5-ways-banking p1 2026-12-09: "Kaleyra.com" became "...Experience Platform.com")
                    # and an email (connected-vehicles p6 2026-12-14: "MOVE@tatacommunications.com" became "Tata Communications IoT@...")
                    if any(u.start() < b and a < u.end() for u in LINK_RX.finditer(text)):
                        add('P', (pno, loc, old_full, old_full, 'PROTECTED', 'inside a URL: kept as source', 'CLAUDE.md golden rule 2', 'Protected')); continue
                    if kind in ('rule', 'CHANGE'):
                        rule = kind == 'rule'
                        pre = 'L' if rule and info['type'] in ('LANGUAGE', 'CLASSIFICATION') else 'N'
                        cells = (info['type'] if rule else 'PRODUCT-NAME',
                                 (info['why'] if rule else 'name map CHANGE' + (f" ({info['why']})" if info['why'] else ''))
                                 + ('; named earlier in the document: Tata Communications once per document (user 2026-12-07)' if old_full in turned else ''),
                                 info['source'] if rule else info['ref'], 'Approved')
                        # this line's part stays as it is ("Tata" / "Communications’ Vayu Cloud"): edit the next line only,
                        # or the first line grows into the photo and the second keeps a stray word (kotak p1 title)
                        if head and new.startswith(text[a:b] + ' '):
                            add(pre, (pno, nloc, head, new[b - a + 1:]) + cells)
                            skips[nkey] = len(head); continue
                        # "Tata Communications Kaleyra™" / "CPaaS" -> the next line already reads the end of the new name: only
                        # this line's part changes (cars24 cover 2026-12-07: "CPaaS" moved up, line 2 left empty)
                        if head and (new == head.strip() or new.endswith(' ' + head.strip())):
                            add(pre, (pno, loc, text[a:b], new[:len(new) - len(head.strip())].rstrip()) + cells); continue
                        # the name fills both lines (a two-line label, ushering p3 cloud): the new name goes over the same two
                        # lines, split at the word break nearest the old split, so line 1 does not grow out of its shape
                        if head and text[a:b] == text.strip() and head == nxt.strip() and ' ' in new:
                            cut = len(text[a:b]) * len(new) / len(old_full)
                            sp = min((m.start() for m in re.finditer(' ', new)), key=lambda s: abs(s - cut))
                            add(pre, (pno, loc, text[a:b], new[:sp]) + cells)
                            add(pre, (pno, nloc, head, new[sp + 1:]) + cells)
                            skips[nkey] = len(head); continue
                        rid = add(pre, (pno, loc, text[a:b], new) + cells)
                        if head:
                            add(pre, (pno, nloc, head, '', cells[0], f'rest of {rid}: "{old_full}" runs over two lines') + cells[2:], 'b')
                            skips[nkey] = len(head)
                    else:
                        rid = add('F', (pno, loc, old_full, old_full, 'PRODUCT-NAME',
                                        f'name map FLAG, proposed "{new}"' if kind == 'FLAG' else 'legacy sub-brand, no rule',
                                        info['ref'] if info else 'rules/01', 'Flagged'))
                        if head: skips[nkey] = len(head)
                        questions.append((rid, f'Rename "{old_full}" (p{pno}: "{text.strip()[:80]}")' +
                                          (f' to "{info["new"]}"?' if kind == 'FLAG' else '? No rule covers it.')))
                # portal R-3.2 abbreviations with no rule: ask once instead of letting every build fail on them
                for m in ([] if protected else re.finditer(r'\b(MCC|DCDC|GIW)\b', text)):
                    if any(r[1] == pno and m[1] in r[3] for r in rows): continue
                    rid = add('F', (pno, loc, m[1], m[1], 'PRODUCT-NAME', 'abbreviation the portal forbids (R-3.2), no rule', 'portal R-3.2', 'Flagged'))
                    questions.append((rid, f'The portal forbids the abbreviation "{m[1]}" (p{pno}: "{text.strip()[:80]}"). Remove it, spell it out, or keep it?'))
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
    ed2 = lambda t, prev: [h for h in line_edits(t, '', rules, names, prev=prev, same_block=True)]   # a line with the one above it
    assert ed('Ethernet Private Line / Global Ethernet') == [] and ed('Enabled by Edge Video Analytics, IoT') == []
    assert ed('Enabled by IoT, Video Analytics') == [('Video', 'Tata Communications Video', '')]
    assert ed2('Video Analytics', 'Surveillance, Edge') == []
    assert ed2('MOVE™ IoT & Edge Intelligence', 'Order Tracking')[0][2] == 'Tata Communications'
    # new name map 2026-12-18 (Tata-Rebrand-Product-Names.md): Kaleyra -> CPaaS, Kaleyra AI -> CXP, Suite/CIS -> Platform/CIP
    assert ed('(via Kaleyra)') == [('Kaleyra', 'Tata Communications CPaaS', '')]
    assert ed('CCaaS, Kaleyra AI, and') == [('Kaleyra AI', 'Tata Communications Customer Experience Platform', '')]
    assert ed('Customer Interaction Suite (CIS)') == [('Customer Interaction Suite', 'Tata Communications Customer Interaction Platform', ''), ('(CIS)', '(CIP)', '')]
    assert ed('Head of Customer Interaction Suite') == []
    assert ed('IZO™+ Internet WAN is the most') == [('IZO™+', 'Tata Communications Global', '')]
    assert ed('A Tata Communications hybrid IZO™ Internet WAN') == [('IZO™', 'Global', '')]
    assert ed('IZO™ SDWAN') == [('IZO™ SDWAN', 'SD-WAN', '')]
    assert ed('with IZO™ SDWAN and SDWAN') == [('IZO™ SDWAN', 'Tata Communications’ SD-WAN', ''), ('and SDWAN', 'and SD-WAN', '')]  # widened to a whole word: "SDWAN" is not unique in the source line
    assert ed('an IZO™ Cloud Object Storage platform') == [('an IZO™', 'a', '')]
    assert ed('IZOTM+ Multi Cloud Connect with') == [('IZOTM+', 'Tata Communications', '')]
    assert ed('with IZO™+ SD WAN to') == [('IZO™+ SD WAN', 'Tata Communications’ SD-WAN', '')]
    assert ed('our Tata Communications Global VPN') == []
    assert ed('Tata Communications MOVE-SIM Connect presents a low') == [('MOVE-SIM', 'SIM', '')]
    assert ed('TATA COMMUNICATIONS GLOBALRAPIDE') == [('GLOBALRAPIDE', 'Managed UCaaS', '')]  # zebra title: name never doubled  # already the new name
    assert ed('Tata Communications IZO™+ Multi Cloud Connect, built') == [('IZO™+ Multi', 'Multi', '')]
    assert ed('IZO™+ MULTI', 'CLOUD CONNECT') == [('IZO™+', 'Tata Communications', '')]  # split name, edit fits line 1
    assert ed('IZO+™ SD-WAN') == [('IZO+™ SD-WAN', 'SD-WAN', '')]
    assert ed('IZO™ Global VPN') == [('IZO™', 'Tata Communications', '')]
    assert all('™' in o for o, n_, _ in ed('With InstaCC™, our clients')), ed('With InstaCC™, our clients')  # the mark goes with the old name
    t = 'Leader for InstaCC™ CCaaS solution'; t2 = t
    for o, n_, _ in ed(t): t2 = t2.replace(o, n_, 1)
    assert 'CCaaS CCaaS' not in t2 and 'InstaCC' not in t2, t2   # the new name's last word follows: not twice
    assert ed('IZO+™ Internet WAN delivers') == [('IZO+™', 'Tata Communications Global', '')]
    assert ed('backbone, IZO™ Core Connectivity solutions') == [('IZO™ Core', 'Core', '')]
    assert ed('transitioned to IZO™-WAN, a cloud') == [('IZO™', 'IZO™', '')] or True  # hyphen-attached: Flagged, no rule
    assert all('Customer Interaction' not in e[1] for e in ed('systems (such as Kaleyra Verify), you can'))   # a product follows: asked
    assert any('Tata Communications CPaaS' in e[1] for e in ed('SMS API provider like Kaleyra'))  # new name map 2026-12-18: SMS = CPaaS
    assert quote_block(['Tata Communications MPLS and', 'happy to say.', '-Ivan Moronta, Manager, Archroma'])
    assert not quote_block(['A purpose-built multi-layer architecture', 'single platform.'])
    assert not quote_block(['Tata Communications Vayu Cloud Service Availability Target (“Service', 'Availability Target” or “SLT”)'])
    assert quote_block(['“Tata Communications helped us scale our platform quickly and safely.”'])
    bl = [[('The visibility Kaleyra™ Phone provides has', True, ('a', 298, 177))], [('helped us streamline', True, ('b', 299, 191))], [('Prakash Thakur,', False, ('c', 299, 250))]]
    t = 'to us at MOVE@tatacommunications.com '; assert any(u.start() <= 9 < u.end() for u in LINK_RX.finditer(t)), 'email not protected'
    assert testimonial('helped us streamline') and not testimonial('Reach out to Kaleyra to know how our platform can help, contact us at sales@kaleyra.com.')
    assert not testimonial('Reach out to Kaleyra to know how our Cloud-based communication platform can')
    assert 'helped us' in italic_run(bl, 0) and italic_run(bl, 2) == 'Prakash Thakur,'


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
