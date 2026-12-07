---
name: rebrand-inplace
description: Rebrand one Tata Communications PDF by editing the source PDF in place (PyMuPDF scripts in tools/inplace/) instead of rebuilding it as HTML. Layout, fonts and photos stay the source's; colours, wording and the designer-level clean-up change. Covers the change map, colour map, design settings, build, and QA. Use for every in-place build or QA job.
---

# In-place rebrand (one PDF)

Reference settings (Network Fabric v3, approved look): `tools/inplace/examples/network-fabric/` (`colour-map.json`,
`design.json`); the delivered PDF is `network/network-fabric-brochure/updated v3 - network-fabric-brochure.pdf` (local only). Visual target: the look of
`network/network-fabric-brochure/updated - network-fabric-brochure.pdf` (the HTML version the user liked): white pages,
Royal→Cobalt hero/bands/footer, solid Royal tiles, white cards with a thin Azure outline, white icon glyphs on dark discs.

Work only inside `jobs/<slug>/` (and the delivery folder). Python: always `python -P -E`; setup once:
`python -m pip install -r tools/inplace/requirements.txt` (PyMuPDF is AGPL: fine for this internal tool, check before
shipping it to anyone else). Keep any helper script in
`jobs/<slug>/02-inplace/`.

## User rules (2026-12-03, they override older notes)
- **Wording only, format stays.** Font, size, weight, line positions **and capitals** are the source's. ALL-CAPS stays ALL-CAPS, Title Case stays Title Case. A change-map row that only changes capitals is `Rejected` with reason "keep source capitals, wording only (CLAUDE.md)". `text_edit.py` also enforces this (`keep_case`).
- Names, minor language fixes (typos, compound hyphens, en dashes, consistent spelling) as CLAUDE.md § Decisions and the NAME-MAP say.
- Colours: only Royal `#003080`, Cobalt `#144CA7`, Azure `#00AAFF`, Grey `#717171` (body text), white. No tints, no teal, no near-black navies. Logos and photos keep their colours.
- Design QA: every rule of `.claude/skills/rebrand-design-qa/SKILL.md` (D1–D12).

## Step 1: change map (builder)
`tools/inplace/automap.py` writes it at intake (`node tools/job.mjs run`); review and extend it by hand only when asked.
Source: `01-analysis/source/text.md`, `layout.md`, the page images, `01-analysis/scan-candidates.md`. `Original` must be the exact text of one line (text_edit finds it per line, case-sensitive);
a change that crosses a line break is two rows (`L-005` and `L-005b`), one per line. Flagged items get an OPEN client question.
`text_edit.py` keeps the source capitals. For a product name that takes the name map's official capitals (CLAUDE.md
"Name-map capitals for product names"), put `[exact-case]` in the row's Reason cell: the Proposed text is then applied
exactly as written.

## Step 2: settings (builder)
1. **Colour map** `02-inplace/colour-map.json` (format: `tools/inplace/examples/network-fabric/colour-map.json`):
   `text` (text colour), `fill` (paths, strokes, gradients), `text_dark` (text that sits on a dark background → usually
   white). Start from the source colours in `jobs/SURVEY.md` (the row for this PDF) and the example map. Run recolor once; its
   last line lists "left unchanged" colours: map every non-palette one by role (dark navies/teals → Royal, mid teals/blues →
   Cobalt, light tints → Azure or white, greys for text → Grey). Leave logo colours (`#3D85C6` Tata wordmark, customer logos),
   pure black/white/grey in masks (`#000000`, `#FFFFFF`, greys in soft masks) alone.
   Optional keys (example with notes: `tools/inplace/examples/colour-map-options.json`; full text at the top of
   `tools/inplace/recolor.py`):
   - `regions`: `[{"page": 1, "bbox": [x0,y0,x1,y1], "bold": true, "text": {...}, "text_dark": {...}}]`: text in that
     area (and/or in a bold font) uses this map first, e.g. a bold Azure highlight → Cobalt while the Azure body captions
     → Grey. Text only; give `bbox` in page points (y down, as in `text.md`).
   - `mesh`: mesh-gradient backgrounds (shading types 4–7; recolor's "shading colours" otherwise leave them as source
     navy). `["#003080", "#144CA7"]` spreads the mesh's luminance onto Royal→Cobalt (the usual choice); `"map"` sends
     every vertex through `fill`; `{"1": [...], "*": "map"}` picks per page.
   - `implicit_black`: `true` or a page list: content drawn without any colour operator (PDF default black) is mapped as
     `#000000` through `text` / `text_dark` / `fill` on those pages.
2. **Design settings** `02-inplace/design.json`: start it as `{"dedupe_links": true, "trim_links": true}` and run `run.sh` once, then run `python -P -E tools/inplace/design.py list <02-inplace/vN-text.pdf>`.
   It lists every top-level paint layer per page with its area and how it changes brightness. Then pick:
   - `remove`: faded textures and washes (large area, small brightness change, makes the page lighter when removed),
     faded photos behind content, drop shadows, decorative squares/blocks in heroes, icon-tile shadows, dark pictures
     behind diagrams.
   - `grid_paths`: proposed automatically (`[[page, [n, ...]]]`, path paint numbers): grid / mosaic tiles drawn as their own
     pattern or translucent path layers, which `list` does not show. Unpainted at the start of `apply`; `[]` keeps them.
   - `card`: pale filled cards/boxes → white with Azure outline (give `[page, op, [x0,y0,x1,y1]]` when the fill fades out).
   - `solid`: a faded/masked bar or tile that must become one solid palette colour (e.g. label tiles).
   - `screen` + `crush_black`: a photo with a black/dark backdrop on a blue hero (no visible rectangle).
   - `gradient_images`: a decorative gradient picture (by `WIDTHxHEIGHT`) → `[dark, light]` palette ramp.
   - `whiten`: icon parts in Cobalt (or other non-white) on Royal discs/bands → white.
   - `white_icons` (NOT for the current social rule: it turns white tiles into band-colour tiles with white glyphs, the opposite of rules/decisions.md "Social icons"; use only for non-social knocked-out icons): `[[page, [x0,y0,x1,y1], "#144CA7", 1.4]]`: white social tiles with a knocked-out glyph (D1) → tile painted in the band colour, glyph placed as a pure-white image with its alpha as a separate mask (no dark edge fringe, D6), scaled about its centre; drop the tiles' shadow ops with `remove`. Band behind must be solid.
   - `text_layer`: invisible searchable text over outlined (vector) text the change map lists as image text.
   - `overlay`: `[page, op, "#003080", 0.55, [x0,y0,x1,y1]]` a translucent palette panel right after a background photo
     op, under the text (text hard to read on a busy photo). Use it instead of an HTML page rebuild.
   - `remove_logo`: `[page, [x0,y0,x1,y1], "image|vector|pixels"]` old izo/vayu logos (scripts find image and vector ones). `pixels`: the logo is part of a bigger page picture; its box in the picture is filled from the picture around it (a vector entry that removes no paths falls back to this).
   - `dedupe_links: true` and `trim_links: true` always (trim cuts neighbouring link areas that overlap, D12).
   - A `solid` whose clip touches a page edge (or is the whole page) bleeds 2 pt past each edge it touches (no light hairline).
   - `white_icons` runs after the layer edits, so tiles on a band made `solid` are measured against the final colour.
   Every field is documented at the top of `tools/inplace/design.py`. Op numbers only stay valid for the same input
   (`vN-text.pdf`); after you change the colour map, re-run `list`.

## Step 3: build and QA loop
```
bash tools/inplace/run.sh <slug> v1      # recolour -> wording -> design -> embed fonts -> QA (about 20 s)
```
- `02-inplace/qa/QA.md`: automatic checks (content, links, portal, WCAG contrast, palette, overlap, link areas).
- `02-inplace/qa/sheet-pNN.png`: source left, output right. Walk every sheet once against D1–D12 and the visual target.
  Zoom only doubtful spots (render a clip with PyMuPDF `get_pixmap(clip=...)` into `02-inplace/`).
- Fix by changing the settings (colour map, design.json, change map), never by hand-editing the PDF. Re-run `run.sh`.
- Known, accepted results to list rather than "fix": dropped duplicate link URLs (one link per visible item), legacy names
  inside protected customer quotes, logo colours.
- Append to `02-inplace/qa/QA.md` (after the last run): "Known, accepted" and a **Design QA** table (page, rules,
  PASS / FIXED what / FAIL why).

## Step 4: deliver
Copy into `network/<slug>/`: `original - <slug>.pdf` (from `00-source/source.pdf`), `updated vN - <slug>.pdf`,
`QA - vN.md`. Update `STATUS.md`.

## Limits of the tools (say so, don't work around them silently)
- `text_edit.py` uses Windows Trebuchet (other fonts: report it). One-line labels are not re-wrapped; paragraphs are.
- Text inside raster images can't be edited: Flag it.
- Type 0 (sampled) gradients are reported by recolor, not changed; mesh shadings with a Function or a non-RGB colour
  space are reported too.
- `embed_fonts.py` (in `run.sh`) embeds the Windows Trebuchet files into non-embedded simple TrueType Trebuchet fonts,
  whole files (subsetting garbles them). Other non-embedded fonts are printed as WARN and fail `check-pdf`: report them.
