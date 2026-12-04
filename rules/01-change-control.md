# 01 — Change control (binding on every pass)

The source PDF is the authority for content. The reference PDFs are the authority for design. The workbooks are the authority for product names. **Nothing else authorises a change.**

## Permission matrix

| Element | Permission | Change-map status |
|---|---|---|
| Tata Communications **product** names | Change **only** if the NAME-MAP status is CHANGE (or the user approves the row in chat) | Approved / Flagged |
| Tata Communications **corporate** name ("Tata Communications", "Tata Communications Ltd.", "TATA COMMUNICATIONS") | Preserve | Protected |
| Customer / company names (including anonymised ones such as "a global healthcare provider") | Preserve | Protected |
| Third-party brands and products (AWS, Microsoft Azure, Zscaler, NetFoundry…) | Preserve | Protected |
| Product claims and technical details | Preserve | Protected |
| Numbers, statistics, dates, percentages, units | Preserve | Protected |
| Quotations (including any typos inside them) | Preserve exactly | Protected |
| Report, award and publication titles | Preserve exactly | Protected |
| Copyright, trademark, legal and footer text | Preserve. If out of date, flag it. Never edit it. | Protected / Flagged |
| All logos (Tata, sub-brand, partner) | Never change. Check alignment only. Flag sub-brand logos. | Protected / Flagged |
| Colours | Change per the palette (brief §6); keep the source colours in content-only mode (brief §8b) | Approved (STYLE) |
| Typography | Change per the guidelines (brief §6) | Approved (STYLE) |
| Generic descriptive wording | Preserve unless explicitly approved | Protected |
| Minor typos, grammar and spelling-variant fixes | Change only per brief §5 and CLAUDE.md "Minor grammar fixes" (2026-12-01), one row per fix. Anything that could change meaning: Flagged | Approved (LANGUAGE) / Flagged |
| Category terms (SD-WAN, SASE, WAN, CPaaS…) | Preserve. Never brand them. | Protected |

**A product name is not a company name.** "Tata Communications" on its own is the company and is never touched. "IZO™ Multi Cloud Connect" is a product and may be renamed if approved. "Microsoft Azure" is a third party and is never touched.

## Strict rules

1. **No invention.** Never add claims, statistics, descriptions, benefits, technical details, customer information or marketing language that is not in the source.
2. **No unauthorised rewriting.** Do not paraphrase, shorten, improve, restructure or reorder content for style. Reflowing a line break is layout, not rewriting. Redesigning a poorly formatted page from the reference (brief §8a, user 2026-11-30) is also layout: the content and its reading order stay the same.
3. **Protected entities stay unchanged.** This covers company, customer and partner names, third-party brands, product names not explicitly approved for renaming, quotations and legal text.
4. **Explicit authorisation.** Every content change needs: page, original wording, replacement wording, source of approval (a NAME-MAP row ref such as `Portfolio!Network!R9`, a rule number such as `brief §5 UK spelling`, or "user, chat <date>"), and a reason. **If no explicit rule justifies it, do not make it.**
5. **Ask before assuming.** If nomenclature is ambiguous, a mapping is missing, or a change could alter meaning: leave the original untouched, set the row to **Flagged** and add a client question. Never guess.
6. **Scope.** Analyst reports (IDC, ISG, Frost & Sullivan, Avasant, Gartner, Omdia…) are out of scope: stop and tell the user. Joint or co-branded pieces keep every logo unless the user says otherwise.

## Change Control Manifest (in `approved-change-map.md`)

The scripts parse this table. Keep the exact column order, one row per occurrence, and IDs of the form `PREFIX-NNN`.

| ID | Page | Line | Original | Proposed | Type | Reason | Source | Status |
|---|---|---|---|---|---|---|---|---|
| N-001 | 1 | P1.L4 | IZO™ Multi Cloud Connect | Tata Communications Multi Cloud Connect | PRODUCT-NAME | Rearchitecture, first mention | Portfolio!Network!R9 + Nomenclature!All Products!R7 | Approved |
| P-001 | 2 | P2.L3 | Tata Communications | Tata Communications | CORPORATE-NAME | Corporate name | rules/01 | Protected |
| P-002 | 2 | P2.L9 | Microsoft Azure | Microsoft Azure | THIRD-PARTY | Third-party brand | rules/01 | Protected |
| P-003 | 3 | P3.L12 | 500 Mbps | 500 Mbps | NUMBER | Technical figure | rules/01 | Protected |
| P-004 | 4 | P4.L20 | © 2021 Tata Communications Ltd… | © 2021 Tata Communications Ltd… | LEGAL | Legal text. Year looks old: flagged separately as Q-1 | rules/01 | Protected |
| L-001 | 1 | P1.L9 | centers | centres | LANGUAGE | UK spelling | brief §5 UK spelling | Approved |
| F-001 | 5 | P5.L7 | IZO™ Internet WAN | IZO™ Internet WAN | PRODUCT-NAME | Sheet says awaiting approval (NAME-MAP: FLAG) | Portfolio!Network!R10 | Flagged |

ID prefixes: `N` name, `L` language, `P` protected, `F` flagged, `S` style/logo (non-text), `R` rejected.

- **Status values:** `Approved`, `Protected`, `Flagged`, `Rejected`. Only `Approved` rows may differ between source and output. Everything else is immutable.
- **Original** must be the exact text as it appears in `text.md` for that line, so the scripts can find it. For a removal write `(removed)` in Proposed.
- Style rows (`S-…`, Type `STYLE`/`LOGO`/`COLOUR`/`LAYOUT`) describe visual changes. The text diff ignores them.
- Protected rows are required for every third-party brand, customer name, quote, legal line and the key numbers. `tools/compare.mjs` counts them in the output.
