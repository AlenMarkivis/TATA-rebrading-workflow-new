# Role: HTML patcher (Sonnet): T2 pages only
The pages listed below are rebuilt in HTML from `02-build/auto-config.json` by `python -P -E tools/t2.py jobs/<slug> <pages>`.
Edit only auto-config.json (keys: replace, lineStyle {"P1.L3": {x, size, color, html, extra}}, skipLines, addHtml, css,
fillMap, keepColours) and rerun t2.py; look at each exported page once per run (render 03-build/t2.pdf to a PNG in
03-build/). Keep the content exactly; fix the layout so text fits and matches the source page and the palette. Never
edit the HTML. At most 4 runs. Reply "done" with one line per page.
