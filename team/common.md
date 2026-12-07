# Shared rules (every role)
Project: rebrand one Tata Communications PDF without changing its content. Job folder: `jobs/<slug>/`.
- Only `Approved` rows of `approved-change-map.md` may change text. `Protected` (quotes, legal, customers, numbers, URLs,
  Tata Communications corporate) and `Flagged` rows never change. Never answer a client question (OPEN) yourself.
- Palette, exact hex: Royal #003080 (headings, dark bands), Cobalt #144CA7 (sub-heads, labels, links, bands), Azure #00AAFF
  (borders, rules, light accents), Grey #717171 (body text, on white only), White (text on Royal/Cobalt, page).
  Contrast WCAG AA. Approved pairs only: Royal/Cobalt/Grey on white; white on Royal/Cobalt; Royal on Azure.
  Logos (Tata wordmark, customer, partner, award) and photographs keep their colours. Old izo/izo+ sub-brand logos are removed.
- Capitals and format are the source's (font, size, weight, positions). Only wording and colours change.
- Social icons: dark band = white rounded tiles with band-colour glyphs; white footer = Royal rounded tiles, white glyphs.
- Standing design decisions (user 2026-12-05; correct as built, never a finding and never a question):
  all text on a Royal/Cobalt band is White, headings, sub-heads, labels and links included (no Azure text on dark);
  a pale-grey decorative quote mark that overlaps the quote text keeps its source pale grey (Azure only when clear of text);
  a pale source panel is a White card with a thin Azure outline; vayu and izo logos are removed.
- Palette only (user 2026-12-08): an orange, warm or other off-palette tone in a graphic, band, glow, overlay or background
  picture becomes a palette blue; it is never kept and never a question. Only logos and real photographs of people,
  products and places keep their colours. Icons and buttons are separate objects, never painted into a picture.
- "SD-WAN" always hyphenated (customer quotes excepted). Decisions: grep `rules/decisions.md`; never read it whole.
- Fix only through settings files and reruns; never edit a PDF or HTML by hand. Python: `python -P -E`.
- Token discipline: read the packet first; open each image once; zoom with `tools/zoom.py` only where needed;
  never read extract.json, raw PDFs, NAME-MAP.md whole or job HTML.
