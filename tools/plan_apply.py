"""Merge agent output into a job's settings, with validation (agents never write the change map directly).

  python -P -E tools/plan_apply.py proof jobs/<slug> <proofreader-reply.json>
      accepted grammar candidates + validated additions -> Approved L- rows (minor grammar). An addition whose
      "original" is not inside one unprotected line of that page, or that overlaps an existing row, is dropped (logged).
  python -P -E tools/plan_apply.py plan jobs/<slug>
      05-qa/JOB-PLAN.json -> fit options on change-map rows, colour decisions into colour-map.json (and colour client
      questions), tiers into job.json. Suggested answers are recorded for the user, never applied.
"""
import json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools/inplace'))
PAL = {'#003080', '#144CA7', '#00AAFF', '#717171', '#FFFFFF'}
GRAMMAR_SRC = 'CLAUDE.md decision 2026-12-01 (minor grammar)'


def table_insert(md, rows, section='## Client questions'):
    """Insert table rows right before `section` (the end of the change-control table)."""
    i = md.index(section) if section in md else len(md)
    head = md[:i].rstrip('\n') + '\n'
    return head + ''.join(r + '\n' for r in rows) + '\n' + md[i:]


def next_id(md, prefix):
    n = [int(m) for m in re.findall(rf'^\| {prefix}-(\d+)', md, re.M)]
    return (max(n) if n else 0) + 1


def proof(job, reply):
    from grammar_scan import lines_of
    job = pathlib.Path(job)
    cmap = job / 'approved-change-map.md'; md = cmap.read_text(encoding='utf-8')
    data = json.loads(pathlib.Path(reply).read_text(encoding='utf-8'))
    cands = {c['id']: c for c in json.loads((job / '01-analysis/grammar-candidates.json').read_text(encoding='utf-8'))['candidates']}
    lines = lines_of(job / '00-source/source.pdf')
    taken = [(int(c[2]), c[4]) for c in (l.split('|') for l in md.splitlines()) if len(c) > 9 and re.match(r'\s*[NLFP]-', c[1])
             for c in [[x.strip() for x in c]]]
    new, log = [], []
    todo = [dict(cands[i], why=cands[i]['why']) for i in data.get('accept', []) if i in cands]
    todo += [dict(a, line=None) for a in data.get('add', [])]
    for t in todo:
        pg, orig, prop = int(t['page']), t['original'], t['proposed']
        hit = [(lid, txt, prot) for p, lid, txt, prot in lines if p == pg and orig in txt]
        if not orig or orig == prop: log.append(f'dropped (empty or no change): {t}'); continue
        if not hit: log.append(f'dropped (not in any line of p{pg}): "{orig}"'); continue
        if any(prot for _, _, prot in hit): log.append(f'dropped (protected line): "{orig}"'); continue
        # an addition that is already there ("touchpoints" + "." when the line reads "touchpoints.": AI-first 2026-12-07)
        if prop.startswith(orig) and any(txt[txt.find(orig) + len(orig):].startswith(prop[len(orig):]) for _, txt, _ in hit):
            log.append(f'dropped (already in the source): "{prop}"'); continue
        if any(p == pg and (orig in o or o in orig) for p, o in taken): log.append(f'dropped (overlaps a row): "{orig}"'); continue
        rid = f"L-{next_id(md + chr(10) + chr(10).join(new), 'L'):03d}"   # rows on their own lines, or ^ misses them
        new.append(f"| {rid} | {pg} | {t.get('line') or hit[0][0]} | {orig} | {prop} | LANGUAGE | {t.get('why', 'minor grammar')} | {GRAMMAR_SRC} | Approved |")
        taken.append((pg, orig))
    if new: cmap.write_text(table_insert(md, new), encoding='utf-8')
    rejected = data.get('reject', [])
    (job / '01-analysis/proofread.md').write_text('\n'.join(['# Proofread merge', *new, '', *[f'- {l}' for l in log],
        *[f"- rejected {r.get('id')}: {r.get('why')}" for r in rejected]]) + '\n', encoding='utf-8')
    print(f'proof: {len(new)} L- rows added, {len(log)} dropped, {len(rejected)} candidates rejected')


def plan(job):
    job = pathlib.Path(job)
    p = json.loads((job / '05-qa/JOB-PLAN.json').read_text(encoding='utf-8'))
    cmap = job / 'approved-change-map.md'; md = cmap.read_text(encoding='utf-8')
    for rid, opt in (p.get('fit') or {}).items():
        opts = ' '.join(f'[fit:{o}]' for o in re.findall(r'fit:([a-z-]+)', str(opt)))
        if not opts: continue
        md = re.sub(rf'^(\| {re.escape(rid)} \|(?:[^|\n]*\|){{5}})([^|\n]*)\|', lambda m: f"{m[1]}{m[2].rstrip()} {opts} |" if opts not in m[2] else m[0], md, flags=re.M)
    cm_f = job / '02-inplace/colour-map.json'; cm = json.loads(cm_f.read_text(encoding='utf-8'))
    qs = []
    for h, d in (p.get('colours') or {}).items():
        h, d = h.upper(), str(d).strip()
        if d.lower() == 'keep':
            cm.setdefault('keep', []); cm['keep'] = sorted(set(cm['keep']) | {h})
            for k in ('text', 'fill', 'text_dark'): cm.get(k, {}).pop(h, None)
        elif d.lower().startswith('text:') and d[5:].strip().upper() in PAL:
            # text only (user 2026-12-07 evolving: "orange text to blue"; the orange panels and illustrations keep it)
            cm.setdefault('keep', []); cm['keep'] = sorted(set(cm['keep']) | {h})
            cm.get('fill', {}).pop(h, None)
            cm.setdefault('text', {})[h] = d[5:].strip().upper()
            cm.setdefault('text_dark', {})[h] = '#FFFFFF'   # on a dark band: White (standing rule)
        elif d.lower() == 'flag':
            for k in ('text', 'fill', 'text_dark'): cm.get(k, {}).pop(h, None)
            qs.append(f'Colour {h} is outside the brand palette (may carry meaning). Keep it, or map it to a palette colour?')
        elif d.upper() in PAL:
            for k in ('text', 'fill'):
                if h in cm.get(k, {}) or k == 'fill': cm.setdefault(k, {})[h] = d.upper()
            # text in this colour on a dark band: White (standing rule; vayu-edge-brief p1 2026-12-07 headline came out Azure)
            cm.setdefault('text_dark', {}).setdefault(h, '#FFFFFF')
    # "design is final" notes (user rule 2026-12-05): a blue near Royal/Cobalt/Azure is kept, not mapped onto another
    # palette blue. Mapped anyway, a gradient's dark end stopped matching the dark photo behind it (secure-cloud-backup
    # p1 2026-12-07: the arrow's fade became a block). Entries the user or advisor set (JOB-PLAN colours) still apply.
    meta = json.loads((job / 'job.json').read_text(encoding='utf-8'))
    notes = pathlib.Path(re.sub(r'\.pdf$', '.notes.md', meta.get('source', {}).get('path', ''), flags=re.I))
    if notes.is_file() and 'design is final' in notes.read_text(encoding='utf-8').lower():
        import colorsys
        def near_blue(h):
            hh, s, _ = colorsys.rgb_to_hsv(*(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)))
            return 195 <= hh * 360 <= 235 and s >= 0.5
        set_by = {k.upper() for k in (p.get('colours') or {})}
        kept = [h for h, d in cm.get('fill', {}).items() if d in ('#003080', '#144CA7', '#00AAFF') and near_blue(h) and h not in set_by]
        for h in kept: cm['fill'].pop(h)
        if kept: print(f'design is final: near-palette blues kept as source: {", ".join(kept)}')
    fb = (p.get('design') or {}).get('fill_boxes')   # a fill mapped inside a box only (recolor fill_boxes; evolving p7 bullets)
    if fb: cm['fill_boxes'] = [list(x) for x in {json.dumps(x): x for x in cm.get('fill_boxes', []) + fb}.values()]
    ac = (p.get('design') or {}).get('accept_contrast')   # the user's answer to a contrast question: [{page, bbox, colour, why}]
    if ac: cm['accept_contrast'] = ac
    cr = (p.get('design') or {}).get('colour_regions')   # text mapped by page area (sbcaas p3 map labels keep Azure for the legend)
    if cr:   # pinned: contrast_fix leaves this colour alone there (the user's decision)
        cr = [dict(x, pinned=True) for x in cr]
        cm['regions'] = [x for x in cm.get('regions', []) if x not in cr] + cr
    cm_f.write_text(json.dumps(cm, indent=1), encoding='utf-8')
    dz = p.get('design') or {}
    if dz:   # layer ops from design.py propose / the advisor: [page, op] (an op in both lists counts as removed)
        df = job / '02-inplace/design.json'; d = json.loads(df.read_text(encoding='utf-8')) if df.exists() else {}
        rm = {tuple(x[:2]) for x in d.get('remove', []) + dz.get('remove', [])}
        rm -= {tuple(x[:2]) for x in dz.get('keep_ops', [])}   # the user's veto (tx-hub p2.18: the AI CSAT disc taken for a box)
        d['remove'] = sorted([list(x) for x in rm])
        d['card'] = sorted([c for c in d.get('card', []) + dz.get('card', []) if tuple(c[:2]) not in rm], key=lambda c: c[:2])
        d['card'] = [c for i, c in enumerate(d['card']) if not i or c[:2] != d['card'][i - 1][:2]]
        for k in ('paper', 'flatten', 'hue_shift', 'social_tiles', 'white_buttons', 'blend_images', 'remove_images', 'drop_shadows', 'unblend_photos', 'pattern_colours', 'warm_gradients', 'warm_keep', 'blue_images', 'blue_keep', 'blue_only', 'logo_band', 'move', 'overlay', 'grid_paths', 'clean_bg_grid', 'shading_stops', 'blue_patterns', 'solid', 'unmatte_pages', 'untint_bg', 'ps_ramps', 'chart_marks', 'straight_clip', 'soft_white_edge', 'picture_text'):   # patterned paper -> white; faded cells -> solid; teal artwork -> Cobalt; social/contact on dark -> white; navy pictures -> page colour
            if k in dz: d[k] = dz[k]
        if 'remove_logo' in dz: d['remove_logo'] = dz['remove_logo']   # old izo logos: deleted from the page, never covered
        if dz.get('image_keep_rows'): d['image_keep_rows'] = {**dz['image_keep_rows'], **d.get('image_keep_rows', {})}   # logo in a wordmark lockup
        if dz.get('feather'): d['feather'] = {**dz['feather'], **d.get('feather', {})}   # soft image edges (user notes)
        if dz.get('gradient_images'): d['gradient_images'] = {**dz['gradient_images'], **d.get('gradient_images', {})}   # advisor's own ramps win
        df.write_text(json.dumps(d), encoding='utf-8')
    if qs:
        n = next_id(md, 'Q')
        md = md.rstrip('\n') + '\n' + ''.join(f'| Q-{n + i} | colour | {q} | OPEN (default: keep the source colour) |\n' for i, q in enumerate(qs))
    cmap.write_text(md, encoding='utf-8')
    meta_f = job / 'job.json'; meta = json.loads(meta_f.read_text(encoding='utf-8'))
    for pg in meta.get('pages', []):
        t = (p.get('tiers') or {}).get(str(pg['page']))
        if t in ('T0', 'T2', 'manual') and t != pg['tier']: pg['tier'], pg['reasons'] = t, pg.get('reasons', []) + [f'advisor: {t}']
    meta['suggested_answers'] = p.get('answered') or {}
    meta_f.write_text(json.dumps(meta, indent=1), encoding='utf-8')
    print(f"plan: fit {len(p.get('fit') or {})}, colours {len(p.get('colours') or {})}, colour questions {len(qs)}")


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    {'proof': lambda: proof(*sys.argv[2:4]), 'plan': lambda: plan(sys.argv[2])}[sys.argv[1]]()
