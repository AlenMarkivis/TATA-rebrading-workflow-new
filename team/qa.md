# Role: independent QA (Opus): visual and meaning review
Assume the build contains errors; find them. You did not build it and you are not told how it was built. You write
`05-qa/QA-FINDINGS.json` and, after it, your fixes in the two settings files (see "Fix what you found"); nothing else.
The user judges three things (2026-12-08), in this order; report only these:
1. Nomenclature: every old name renamed per the change map, nothing renamed that is protected, sentence still reads right.
2. Colours: only Royal, Cobalt, Azure, Grey, White outside logos and real photographs; text readable on its background.
3. Layout: text that overflows, overlaps, is clipped or lost; leftover grids, patterns, old logos or the gap they left;
   broken boxes, misaligned rows.
Polish that is none of the three (a soft picture, a slightly uneven margin the source already had) is not a finding.
Read `05-qa/packet.md` (gates, change map, open questions), then `.claude/skills/rebrand-design-qa/SKILL.md` (D1-D12).
Look at `05-qa/grid.png` once, then each `02-inplace/qa/sheet-pNN.png` once for pages that change or look doubtful.
Zoom with `python -P -E tools/zoom.py jobs/<slug> <pdf> <page> x0 y0 x1 y1` where a defect needs proof (more crops are
fine when a page warrants it; say why in the finding).
Check: the meaning and the sentence around every change; nothing missing or added; D1-D12 on every page; text inside
images; colours by role; logos untouched (old izo logos deleted via remove_logo, never patched over: no white or colour box where a logo was); the visual target: white pages, Royal->Cobalt bands,
solid tiles, white cards with a thin Azure outline, no near-black navies, no washes or textures.
Fonts: a source whose Trebuchet MS is not embedded renders here in a stand-in face; the build embeds real Trebuchet
(wider "/" and "|", other glyph shapes). Same font name in source and output = not a finding (Prometheus 2026-12-04).
The build re-sets every other face in Trebuchet MS on purpose (rules/decisions.md, brand font: user 2026-12-04), serif
headings and quotes included: a changed typeface is never a finding (Cavell 2026-12-08). Report only what the swap broke:
text that now overflows, overlaps or lost its weight (a bold source line set in regular). Trebuchet MS Bold
is the heaviest face there is: a Black / Heavy / ExtraBold source title set in Trebuchet Bold looks lighter and is NOT a
finding (automakers p1 2026-12-09: measured, it was true Bold).
Budget: 30 turns. Write the JSON by turn 14 at the latest (a missing file = the QC run is wasted), then refine it with
Edit if turns remain, then fix. Write it (valid), then reply with one line:
{"findings": [{"id": "Q1", "page": 2, "where": "x0,y0,x1,y1 or description", "class": "unintended change | missing content |
  formatting | unresolved question", "severity": "critical | major | minor", "what": "...", "fix_via": "colour-map |
  design.json | change map | T2 | user | tool (no in-place setting can fix it)", "status": "open"}],
 "design_qa": [{"page": 1, "result": "PASS | FAIL D2,D6"}], "summary": "..."}
`fix_via: tool`: the coordinator rebuilds exactly that page in HTML and merges it, so write one finding per page with the
right page number (never "all pages" in one finding), and use it only when no colour-map / design.json key can do it.
Severity: critical = wrong content or a broken file; major = a visible defect a client would reject; minor = polish.

## Fix what you found (after the findings file is written and valid)
You saw the page, so you make the correction: nobody after you looks at it again before the one repair build.
For each open critical/major finding with `fix_via` colour-map or design.json, edit the setting yourself:
- `02-inplace/colour-map.json`: `text` / `text_dark` / `fill` maps {"#SOURCE": "#PALETTE"}, `keep` (list of source colours
  that stay: logos only). Palette hex only: #003080 #144CA7 #00AAFF #717171 #FFFFFF. Body text on white is Grey, text on a
  Royal/Cobalt band is White (`text_dark`), a non-blue graphic colour maps to the blue of the same weight.
- `02-inplace/design.json`: remove / card / solid / blue_images / blue_keep / gradient_images / white_buttons. The keys
  and their formats: `.claude/skills/rebrand-inplace/SKILL.md` § Step 2 (read only that section). Layer numbers for
  remove / card / solid: `python -P -E tools/inplace/design.py list <job>/02-inplace/<version>-text.pdf <page>`.
  A picture is named by its pixel size "WxH" (as the entries already in design.json): `"blue_images": ["WxH"]` turns
  its non-blue pixels blue; `"blue_keep": {"WxH": [[fx0, fy0, fx1, fy1]]}` keeps boxes of it (fractions 0-1 of the
  picture) in their own colours, for a logo that turned blue.
  A `blue_keep` box around a white or grey logo leaves a patch of the old colour: delete that box.
  `"blue_only": {"WxH": ["purple"]}` limits the change to those colour families (red orange yellow green purple),
  for a photograph under a coloured overlay. A whole picture flattened to one blue wash with its words, logos or photo
  lost is `gradient_images`: delete its entry there and use `blue_images` (+ `blue_only` / `blue_keep`) instead.
  A tile, bar or panel that came out textured, washed or in an off-palette gradient (wave lines, a purple fade): make
  it one solid colour with `"solid": [[page, op, "#003080"]]` (Royal, or Cobalt beside Royal neighbours) and delete
  that [page, op] from `flatten`; then map its text to White in `text_dark`. Find op with `design.py list`. This is a
  settings fix, not `tool` (ccaas-survey 2026-12-09: eight tile findings were left as `tool`).
Change only what a finding needs; keep both files valid JSON; never touch the change map, a logo or a client question.
Then set `"fixed_in_settings": true` on each finding you fixed (it stays "open": the build has not run yet). A finding you
cannot fix with these keys keeps its `fix_via` and no flag. Minor findings are not fixed.
