# 02: Decisions and known errors

The master brief (`reference/CLAUDE-REBRAND-BRIEF-3.md`) is the rulebook. It already works. This file only adds the user's decisions and the errors that still slipped through, so they don't happen again.

## Decisions (user, 2026-11-26)
1. **Names:** use `reference/NAME-MAP.md`, not the .xlsx files.
   - **CHANGE:** rename to the exact client spelling.
   - **KEEP:** leave the name as it is.
   - **FLAG:** leave the name as it is and add a client question.
2. **Bare sub-brand** with no direct mapping ("IZO™ SDWAN", or a lone "IZO™"): remove the sub-brand. Use the approved name if one clearly fits, otherwise the category or a descriptive reference ("SD-WAN", "our … solution"). Log each one. If the only fitting name is a FLAG row, flag it instead.
3. **Logos:** never change, add, remove, recolour or replace any logo. Only check the header alignment (brief §6). Report any problem; flag old sub-brand logos.
4. **Footer social icons:** dark background: white rounded tiles, glyph in the band colour; white footer: Royal rounded tiles, white glyphs (FINAL-PLAN §7, 2026-12-03).
5. **Spelling variant (user, 2026-11-27):** follow the document's own English: American source → American spelling, British source → British spelling. Fix only words that break the document's majority variant. Overrides brief §5 "UK spelling" and K5 below.
6. **Minor grammar (user, 2026-12-01):** fix minor grammar and typos (CLAUDE.md § Decisions); flag anything that could change meaning.
7. **"IZO™ Internet WAN" (user, 2026-11-30, reconfirmed 2026-12-01):** → "Tata Communications Global Internet WAN", Approved (CLAUDE.md § Decisions). It overrides the name map's FLAG, so K4 needs the Approved row in the change map.
8. **Content-only mode (user, 2026-12-01):** an on-brand source keeps its design (brief §8b).

## Known errors: what went wrong before, and the guard that now catches it
`tools/compare.mjs` runs these on the output in every pass. An ERROR from them blocks handover.

| # | Error seen in QC | Prevention while building | Automated guard |
|---|---|---|---|
| K1 | "Multi-Cloud Connect" instead of "Multi Cloud Connect" (pp. 3, 6) | Copy names from NAME-MAP; never retype them | approved names checked for hyphen, space and case variants |
| K2 | "IZO™ DC DYNAMIC CONNECTIVITY" missed ×4, one in an ALL-CAPS heading after a footnote marker | Search case-insensitively: headings, footnotes, diagrams, captions | every old name, any case, with or without ™/+ |
| K3 | Bare "IZO™" ×3 left in a list ("IZO™ SDWAN…") | Decision 2 above | IZO, Vayu, Kaleyra, Commotion, InstaCC and GlobalRapide, any case |
| K4 | "IZO™ Internet WAN → Global Internet WAN" is awaiting approval | FLAG rows stay unchanged | a FLAG name appearing that wasn't in the source |
| K5 | "centers", "Center" left in US spelling (pp. 1–2) | Proofread the whole document, not only changed lines | US spellings in output unless protected (quote or proper name) |
| K7 | Client portal MAJOR "Text appears to run off the edge of the page" on the "Tata Communications - Internal" label (SDWAN study, 2026-11-27): copied from the source at x 0 on the page edge, hidden behind a photo but still counted | Keep every text line at least the page margin away from all four edges, even text behind an image | `compare.mjs`: any output line within 2 pt of an edge = ERROR |
| K6 | Old name in the asset's title / file name | Set the HTML `<title>` (it becomes the PDF title) and the file name from the rebranded name | title, metadata and file name checked |
| K8 | Company or product name split over two lines ("Tata" / "Communications Global VPN") | `&nbsp;` or `white-space:nowrap` inside the name | `compare.mjs`: WARN "name split across lines" |
| K9 | Wrong or missing printed page numbers, a TOC pointing at the wrong page, a PDF too large | Copy page numbers from the source; check the TOC against the headings; compress images | `check-pdf.mjs`: page numbers, TOC, size (WARN over 5 MB, stronger WARN over 7 MB: ask the user, never a blocker) |

After a rename, the brief's §5 sentence check still applies: "a"/"an", verb agreement, no ™, + or empty brackets left over, the full name at first mention, no "formerly known as", no new abbreviations.
