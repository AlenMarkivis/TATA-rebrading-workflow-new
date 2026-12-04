# Tata Communications PDF rebrand: brief for Claude

Paste this whole file into Claude, then attach:
1. the PDF to rebrand
2. the reference case studies: *Appointment Booking* (the colour reference, user 2026-12-01), *Secure Low Latency US Healthcare Application Access* and *On-Demand Cloud Connectivity for Motorsport Events*
3. `Tata_Communications_Nomenclature Guidance By Client.xlsx` (the client's product names)

---

## Your task

Rebrand the attached PDF to match the Tata Communications reference case studies. Keep 100% of the content.

Deliver 3 files in a new folder named `<document-name>-rebrand/`:
1. **Editable HTML.** One self-contained file with every image embedded. All text must be live text.
2. **PDF** exported from that HTML. Same page count, page size and orientation as the source.
3. **CHANGE-LOG.md.** Record every change with page numbers and before → after wording, plus open questions.

Also add page-by-page change notes I can paste into our tracker.

## 0. Check scope first

- **Analyst reports are out of scope.** If the PDF is an analyst report (IDC, ISG, Frost & Sullivan, Avasant, Gartner, Omdia or similar), stop and tell me. Don't work on it.
- **Joint and co-branded pieces** (for example Tata Communications and TCS): keep every logo exactly as it is unless I say otherwise.

## 1. Content: nothing lost, nothing invented

- [ ] Every word of the source is present in both the HTML and the PDF. Prove it: compare the word lists of the source and the output, and list every difference.
- [ ] All figures match: percentages, counts, dates, sample sizes and footnote numbers.
- [ ] Headings, captions, chart labels, table text, quotes, sources and footnotes are all there.
- [ ] The HTML and the PDF contain identical text.
- [ ] Change wording only for genuine typos and grammar errors (see section 5). Odd but correct wording stays as written; flag it.

## 2. Don't touch

- [ ] Quotations
- [ ] Report, award and publication titles (for example "Defense News" or a Gartner Magic Quadrant title)
- [ ] Footers and copyright lines. If they look out of date (for example "© 2020"), flag them and don't edit.
- [ ] Partner, analyst and co-brand logos
- [ ] Third-party product names (AWS, Microsoft Teams, NetFoundry, Zscaler and similar)

## 3. Product names (client nomenclature file, All Products sheet)

- [ ] Rename old product names only as the client file approves.
- [ ] Use the full name ("Tata Communications …") at the first mention, then the approved short reference.
- [ ] Look for names everywhere: headings, body text, call-outs, tables, charts and diagram labels.
- [ ] No new abbreviations (for example never "MCC"), and no "formerly known as" lines.
- [ ] Copy the exact spelling and capitalisation from the client file.
- [ ] No leftover IZO, Vayu, Kaleyra or Commotion branding, including the izo™ logo.
- [ ] **Headings decide branding.** A generic phrase in body text (for example "our private cloud connectivity") is not a product name. Rename it only if it is a heading or clearly names the product.
- [ ] **If the client file doesn't clearly cover a name, don't guess.** Leave the name as it is and list it as a question for the client.

## 4. Category names (never brand these)

- [ ] SD-WAN, SASE, WAN, NaaS, CPaaS, SMS, IoT, LoRaWAN, Kubernetes, SaaS, API and similar stay as they are.

## 5. Typos, grammar and language

- [ ] Proofread the whole document, not only the sentences you changed.
- [ ] Fix **minor** errors only (user, 2026-12-01; full list in CLAUDE.md § Decisions "Minor grammar fixes"):
  - genuine typos and spelling mistakes
  - missing or doubled words, "a"/"an"
  - subject–verb agreement and possessives ("it’s" for "its")
  - missing full stops, stray commas, missing or doubled spaces
  - inconsistent hyphenation and capitalisation (not official names)
- [ ] Never reword, restyle or restructure. A fix that could change technical, legal or intended meaning is Flagged with a question, not made.
- [ ] Hyphenation: "fully integrated", not "fully-integrated" (no hyphen after an "-ly" word). Write "decision-making".
- [ ] **UK spelling:** organisation, optimise, colour, centre, fibre, fuelled. Exception: proper names keep their spelling (Defense News).
- [ ] **Sentence case for headings and general words.** Product names, brand names and acronyms keep their official capitals. Headings set in all capitals as a design choice: flag them rather than change them.
- [ ] Make numbers and terms consistent: "4,000+" to match "50,000"; the same capitalisation of a term throughout.
- [ ] Re-read every sentence where a name changed. Check "a" or "an", verb agreement, and that no ™, + or empty brackets are left over.
- [ ] Log every fix with its page and the before → after wording.

## 6. Branding

- [ ] **Colours (user, 2026-12-03, from the client meeting): only these five colours, exact hex** (replaces the 2026-12-02 swatch set; every earlier palette colour, e.g. `#2569A7`, `#195ED0`, `#3877DD`, `#40BEFF`, `#C9ECFF`, `#666666`, `#000000`, `#002159`, is no longer approved):
    - Royal Blue `#003080` (RGB 0 48 128, Pantone 7687 C)
    - Cobalt Blue `#144CA7` (RGB 20 76 167, Pantone 4153 C)
    - Azure Blue `#00AAFF` (RGB 0 170 255, Pantone 7688 C)
    - Tata Communications Grey `#717171` (RGB 113 113 113, Pantone Cool Grey 9C)
    - White `#FFFFFF` (page background, and text on a dark blue)
    - No tints, no black, no other greys. A blue may be used as a semi-transparent overlay on a photo; text on it must still pass the contrast rule.
- [ ] **Colour roles** (user, 2026-12-03: the blues for headings, graphics, overlays, icons and icon backgrounds; the grey for paragraph text; white for text on a dark background):
  - headings and dark figures: Royal `#003080`
  - sub-heads, labels, number circles, KPI figures, links and buttons: Cobalt `#144CA7` (Royal also fine)
  - body and paragraph text: Grey `#717171`, on white only
  - header band, footer bar, dark call-outs and flow panels (white text): Royal `#003080` or Cobalt `#144CA7`, or the gradient `#003080` → `#144CA7`. Azure may end a decorative gradient only where no text sits on it
  - light panels and cards: white with a 0.75 pt Azure `#00AAFF` border, or a solid Azure panel with Royal text; borders, rules and card outlines Azure `#00AAFF`
  - icons: Royal or Cobalt line icons on white; white icons on a Royal/Cobalt disc; Royal icons on an Azure disc. Bullets: Cobalt (Azure bullets are too faint on white)
- [ ] **Contrast (user, 2026-12-03: "if the text is not readable, we don't stand a point")**: every text run must meet WCAG AA: 4.5:1, or 3:1 for large text (≥ 18 pt, or ≥ 14 pt bold); icons that carry meaning 3:1. `contrast-check.mjs` (run by `qc.mjs`) measures it against what is really painted behind the text. The approved text/background pairs:

  | Background | Text | Ratio |
  |---|---|---|
  | white | Royal `#003080` | 12.1 |
  | white | Cobalt `#144CA7` | 8.0 |
  | white | Grey `#717171` | 4.9 |
  | Royal `#003080` | white | 12.1 |
  | Cobalt `#144CA7` | white | 8.0 |
  | Azure `#00AAFF` | Royal `#003080` | 4.7 |

  Never: Azure text on white (2.6), white text on Azure (2.6), grey text on any blue (≤ 2.5), Cobalt on Royal (1.5). Text over a photo needs a Royal/Cobalt band or overlay behind it. If no approved pair fits the design, don't improvise: ask the user (an OPEN question).
- [ ] **Any other colour is Flagged** (user, 2026-12-02, palette updated 2026-12-03): a colour outside the swatches that is not one of the roles above (source colours such as red, teal, purple or orange, legend colours, colours inside images or kept artwork, colours on content-only pages) stays unchanged and goes to the user as an OPEN question with the hex, where it is, and the nearest swatch. Never recolour it on your own. Logos are never recoloured and are not asked about.
- [ ] **Typeface:** Trebuchet MS throughout, embedded in the PDF.
- [ ] **Logos:** do not change any logo. Check alignment only (see below).
- [ ] **Header logos (client reference):**
  - The TATA COMMUNICATIONS wordmark's visible left edge sits exactly on the body-text left margin.
  - The TATA symbol's visible right edge sits the same distance from the right page edge.
  - The wordmark is middle-aligned with the word "TATA" under the symbol.
  - Use the same pair on every page. On dark-topped pages use the white versions at the same size and position.
  - Measure the visible logo, not the image box, because logo images have transparent padding.
- [ ] **Footer** (colours per the 2026-12-03 palette above):
  - Royal `#003080` bar or the Royal → Cobalt gradient, white text
  - CONTACT button: Azure `#00AAFF` with Royal text, or white with Royal text
  - social icons: dark background = white rounded tiles with band-colour glyphs; white footer = Royal tiles with white glyphs (rules/decisions.md, 2026-12-03)
  - the X icon instead of the Twitter bird
  - page numbers in the reference style
- [ ] **Fabric texture:**
  - Add it only on pages where the source had a background texture.
  - Keep it subtle: about 30% strength, blended over the background colour.
- [ ] Recolour charts, icons, tables and diagrams consistently. Keep people's skin tones natural.

## 7. Images

- [ ] Photos must be sharp and undistorted. If recolouring damages a photo, use the original or a clean, similar high-resolution replacement.
- [ ] Photos that meet a white background fade smoothly into it, with no grey haze and no hard edge where the fade starts or ends.
- [ ] No gaps, stray lines or seams at the edges of images, bands or waves.
- [ ] Text must stay readable over images.

## 8. Layout

- [ ] Same page count, page size and orientation as the source.
- [ ] Place text at the source positions and point sizes. Paragraphs wrap to the same number of lines where possible.
- [ ] Run an automated check that no text overflows, overlaps, is clipped or runs off the page.
- [ ] Look at every page of the exported PDF, and also render it a second, independent way (for example pdf.js), not only in Chrome.
- [ ] No text appears twice in the PDF's searchable text. Don't use CSS text-shadow; it duplicates text.
- [ ] Don't use semi-transparent (rgba) CSS gradients. Some PDF viewers draw them pink. Use solid colours, SVG gradients or PNG overlays instead.
- [ ] Never break a line inside "Tata Communications" or an approved product name: use `&nbsp;` or `white-space:nowrap` (user, 2026-12-01).
- [ ] Printed page numbers match the source and run in sequence. Table-of-contents entries match the real headings and their pages (user, 2026-12-01).
- [ ] Final PDF ≤ 5 MB where possible (7 MB at most). Not a hard check: if it stays over 5 MB after compressing images, ask the user before delivery (user, 2026-12-01).

### 8b. Content-only mode (user, 2026-12-01)

If the source is already on-brand (Tata blue/white palette, Trebuchet MS, current logo and footer), or the user asks for content-only work: keep the source design (layout, images, footer, and colours that are swatch colours: any other colour is Flagged and asked, §6) and apply only the Approved text rows. Log one `S-` LAYOUT row "KEEP DESIGN (content-only)" with the reason. §6 colour and footer changes and §8a don't apply; §1–§5, the §8 layout checks, §9 and §10 still do.

### 8a. Redesign mode (user, 2026-11-30)

**Only for pages the user names before the build (user, 2026-12-03)**; every other page keeps the source design and layout with small fixes only, and the builder never chooses pages itself. Typical reasons a user names a page: cramped, broken or inconsistent layout, misaligned text, busy or cluttered image backgrounds, or low-resolution decorative art. Such a page is **redesigned completely from the reference PDFs**, not copied from the source layout. Only the design changes; the content stays the same.

- [ ] **Content is identical:** every word, number, quote, link, list item, table, chart, diagram, content photo, logo and image text is present, unchanged except by Approved rows, in the source reading order. All of §2–§5 still applies.
- [ ] **The design follows the reference:** grid, margins, header, title band, type scale, colour use, call-outs, icon style and footer come from the closest page type in `reference/profile/*`.
- [ ] Decorative or background images may be dropped or replaced with a reference-style treatment (solid brand colour, reference pattern, clean photo crop). Images that carry meaning (diagrams, charts, product or customer photos, logos) stay.
- [ ] Logos keep their artwork unchanged (rules/02). Their placement follows the reference.
- [ ] Page size and orientation stay as in the source. Keep the page count; if the content cannot fit the reference layout, flag it rather than cut or shrink below legible size.
- [ ] §8 "text at the source positions" does not apply on a redesigned page; the overflow, overlap, clipping and duplicate-text checks still do.
- [ ] Log one `S-` row per redesigned page: Type `LAYOUT`, Proposed "REDESIGN per reference <ref>", with the reason.

## 9. Editability

- [ ] All text is real, editable text: no outlines, and no text baked into images.
  - If artwork contains text, remove it from the image and set it as live text on top.
- [ ] Charts, tables, maps and diagrams are rebuilt as editable SVG or HTML where possible.
- [ ] Images stay separate assets, with no full-page screenshots or flattened pages.
- [ ] Text in the PDF can be selected and searched.
- [ ] Reading order matches the source. For example, the copyright line stays where it was in the PDF's text order.

## 10. Links and handover

- [ ] Keep every source link and check it works: website, CONTACT and socials. Flag odd destinations such as login redirects, old domains or misspelt URLs.
- [ ] The CHANGE-LOG covers:
  - branding changes
  - product-name changes, with the client-file row each one is based on
  - text fixes, before → after
  - items flagged for review
  - QC results
- [ ] Provide tracker notes listing page-by-page changes.

## Working rules

- **Ask, don't assume.** Ask before any change the client hasn't approved, such as product names, removing content or changing a claim. Ask on scope questions, and list the open questions at the end.
- **After the first build, edit the final HTML directly.** Don't regenerate it from a template, or later fixes will be lost.
- **Back up before overwriting.** If the PDF is open and locked, save it as `<name>_UPDATED.pdf` and tell me.
- **Finish with a short report:**
  - what changed
  - what was flagged
  - what still needs the client
  - where the files are
