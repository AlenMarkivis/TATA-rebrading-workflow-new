---
name: rebrand-design-qa
description: Design-quality rules for every rebuilt Tata Communications PDF (social icons, clean backgrounds, whole containers, legible icons, one gradient per band, clean edges, centred content), with how to check and fix each. Builders apply them before self-check; QC verifies every rule on every page. Use in Pass 1 and QC of any rebrand job.
---

# Rebrand design QA

The designer reviewed the first network batch (2026-12-03) and flagged the problems below. They are **not** caught by the content checks, so every builder applies these rules and every QC pass checks each rule on each page. A page is not done until every rule passes.

Work order: build → walk this list page by page on `visual/compare-pNN.png` (once each) → zoom only the doubtful spots with `node tools/crop.mjs jobs/<slug> <page> x0 y0 x1 y1` → fix with targeted HTML edits → re-export → re-check only the changed spots.

## D1. Social icons: one standard style
- Every social icon in a PDF comes from **one set**: the same shape, size (about 16–18 pt high), colour, spacing and baseline. No mixing of tiles and bare glyphs (for example a square X tile, a rounded LinkedIn tile and a bare YouTube logo is a FAIL).
- **On white or light backgrounds:** Royal `#003080` rounded tiles with white glyphs (user, 2026-12-03, FINAL-PLAN §7).
- **On Royal or Cobalt backgrounds:** white rounded tiles with the glyph in the band's own colour (knocked out). In place: keep source tiles of this style; do not use design.json `white_icons` (it paints the opposite).
- Keep the source's set of networks and its links. The icons must match each other.
- The icons are vertically centred on the "Follow us on:" label, with equal gaps between them.

## D2. Clean backgrounds, no faded textures behind content
- **No washed-out, faded or low-contrast texture, photo or pattern behind text, cards or diagrams.** If the source's decorative texture would only work as a pale tint, drop it: the background is plain white, or one solid or gradient palette band.
- Photos stay only where the source uses them as photos (hero, content image). Don't add a translucent layer over them to "fade" them behind text.
- Leave no stray fragments: half-cut images, grey rectangles, leftover shadow images, or decorative squares peeking from under cards.
- **No grid or mosaic pattern in a background** (user 2026-12-07), whether baked into an image or drawn as separate vector tiles. Tiles left in the output are a major finding: the fix is `grid_paths` (vector) or `remove_images` (raster), never a recolour.

## D3. Containers are whole, not cropped
- Every box, card, pill, quote container and rounded panel has **all four edges and corners intact**. Nothing is clipped by the page edge, a neighbouring element or an overflowing image.
- Quote marks sit where the source puts them, and they must not cut or notch the container outline (a white gap in the border next to the quote mark is a FAIL).
- Grid dividers inside a container meet the border and each other cleanly: no overshoot, no gap, no crossing lines.
- Check by cropping each container's four corners.

## D4. Icons are legible
- An icon is either a **solid white glyph on a Royal or Cobalt disc**, or a **Royal or Cobalt line icon on white**. It is never faint, semi-transparent, a filled blob, half-filled or clipped.
- Its stroke and detail stay readable at 100% zoom. If the cut icon is fuzzy or tiny, re-cut it larger from the **full-page source render** (icon-font glyphs are missing from the text-stripped render), or use a clean SVG of the same meaning.
- The icon is centred in its disc, with no halo or crescent, at the source size and position.

## D5. One background per band
- A band, header or footer has **one** fill: one Royal→Cobalt gradient (`#003080` → `#144CA7`) **or** one solid palette colour. No solid rectangle left over from auto-build on top of or under the gradient. No hard horizontal seam.
- Use `node tools/html-find.mjs <html> "<band id or colour>"` to list every element at that position, and delete the duplicates.

## D6. Clean edges, no black bounding boxes
- Cut images, logos and icons have transparent edges. They never show a **black or dark matte, halo, fringe or box outline**.
- If a cut-out shows a dark edge, re-cut it with transparency from the graphics render, or put it on a white tile the size of the source tile.
- Logos (customer, partner, award) on a coloured background keep a white tile if the source had one. Never whiten a logo or badge.

## D7. Alignment: centred inside its container
- Text or logos placed on a white strip, band or card are **vertically and horizontally centred** in it, as in the source (for example a sources line sits in the middle of its white strip, not touching its top or bottom).
- Rows of cards and icons share the same top line and spacing. Labels are centred under or next to their icon.

## D8. Keep the page calm and clean
- The page ends up as white plus palette blues, with grey body text only on white.
- No extra decoration that the source didn't have, and no leftover auto-build artefacts.
- When in doubt, simpler is right: remove the artefact rather than tint it.

## D9. Logos and footnotes
- Every logo (Tata Communications, customer, partner, award) is at **full opacity and sharp**. Never faded, washed out or semi-transparent. Zoom on every page that has a logo.
- The **sources and footnote line** uses one text size and one style throughout, including its numbers and separators. It sits on a clean white or solid background, never on a busy photo, and it is clear of the footer.

## D10. Text and typography
- **Body text is Grey `#717171` on white.** Blue is only for headings, sub-heads, labels, figures, links and bold highlight phrases inside body text (as in the source). Blue plain body paragraphs or bullets are a FAIL.
- **Bullets use a hanging indent:** a wrapped line starts under the first word of the bullet text, not under the bullet.
- **Never break a hyphenated term or name at its hyphen** ("SD-WAN", "Tier-1", "first-time-right"). Use a non-breaking hyphen (U+2011), or `white-space:nowrap` on the term. Keep "Tata Communications" and approved product names on one line (CLAUDE.md). A title that can't fit on one line at its size is noted in the CHANGE-LOG, not squeezed.
- **Decorative quote marks never overlap text.** Keep them clear of the first and last words, moving them out to the side or into the margin as the source does.
- **Sentence case** for every heading, sub-heading and **bold run-in label** at the start of a bullet or paragraph ("Inbuilt firewall", "Fixed speed broadband internet:"), except proper nouns, product names and acronyms.
- **Consistent hyphenation and dashes in the whole document:**
  - A compound adjective before a noun is hyphenated: "high-performance network", "industry-leading NPS", "always-on connectivity".
  - The same term is written the same way everywhere ("Tier-1" or "Tier 1", "as-a-service" or "as-a-Service", whichever the document uses most).
  - A parenthetical dash is an en dash with spaces (" – "), not a spaced hyphen (" - ").
  - Separators are spaced evenly ("2025 | 3.").

  These are minor-grammar rows under the CLAUDE.md 2026-12-01 decision. They don't apply inside customer quotes, legal text or protected titles.

## D11. Lines, rules and joins
- All divider lines of one kind (rows in a table or diagram, card borders) share **one colour and one thickness**.
- Where a band meets a photo or another band there is **no visible seam, gap or overlap line**. The join is either clean-cut or a smooth fade, as in the source.
- No icon, image or text is clipped at a band, card or page edge.

## D12. Links
- Every link's clickable area covers **only its own element** (one link per visible item; drop hidden duplicate link areas and list them in the CHANGE-LOG, CLAUDE.md 2026-12-03): CONTACT US, each social icon, each URL. Link areas never overlap each other, and every visible link has exactly one link area.
- The URLs themselves stay exactly as in the source (CLAUDE.md).

## Also learned in batch 1 (don't repeat these)
- **Keep every italic and bold run from the source** (pull quotes, sidebars and sub-heads lost their italics).
- **Never whiten or drop logos and badges.** Award badges, AWS and partner logos went missing in batch 1, so check every logo on a crop.
- Auto-build skips some images as "shadows". Compare the image count per page with the source and add any missing ones.
- Keep helper scripts **inside the job folder** (`02-inplace/` or `05-qa/`), never in a shared scratch folder.
- After QC has started, never re-run auto-build or a builder's run script over the HTML: edit the HTML in place.

## Reporting
Builders add a **Design QA** table to `CHANGE-LOG.md`, and QC adds one to `QC-REPORT.md`. Each row covers one page and one rule (D1–D12), with PASS, FIXED (what you changed) or FAIL (why). QC treats any FAIL as a formatting issue to fix. Anything it can't fix goes back to build.
