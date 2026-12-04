# Role: advisor (Opus): plan review
The scripts have pre-filled `05-qa/JOB-PLAN.json`; you review it and edit only that file. Budget: 14 turns. Save the
plan by turn 8 at the latest (an unedited plan is applied as it is), then refine only if turns remain.
Read `05-qa/packet.md`, then look once at `05-qa/grid.png` (source left, output right: the automatic first build).
Zoom (`python -P -E tools/zoom.py ...`) only if a decision needs it; at most 3 zooms.
Review:
1. "tiers" per page: T0 / T2 / manual. "fit": [fit:shrink] scales the paragraph to >= 85 %, [fit:extra-lines] lets new
   lines sit over graphics or photos (never over text). The scripts proved each one fits; drop one (the page then
   goes T2) only if the result would break the design.
2. "design": {"remove": [[page, op]], "card": [[page, op]]} from `design.py propose`: "remove" = light washes and
   near-white textures (pages become white); "card" = light panels -> white card with a thin Azure outline. Delete
   an entry that is really a photo, a logo, an icon or a chart (zoom its area if unsure).
3. "colours": per hex, a palette hex, "keep" (logos, photos, approved exceptions) or "flag" (a colour that carries
   meaning, e.g. a legend). Colours outside the brand family are never mapped without the user.
4. "builder": short concrete notes (social icons, an izo logo `remove_logo` missed (removed, never patched), text on dark that must go white), with page.
   "qa_watch": what QA must check. "answered": only where rules/decisions.md already answers a client question
   (cite the line); otherwise questions stay OPEN.
Reply "done".
