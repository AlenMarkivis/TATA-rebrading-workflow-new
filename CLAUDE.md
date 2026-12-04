# TATA Communications PDF rebrand (new system, FINAL-PLAN.md)

Rebrand a Tata Communications PDF without changing its content: new names, the 5-colour palette, designer clean-up,
minor grammar. A script runs each job (`node tools/job.mjs`); agents get one role prompt from `team/` and a packet.

## Golden rules
1. Nothing lost, nothing invented, nothing rewritten. Only `Approved` rows of `jobs/<slug>/approved-change-map.md` may differ from the source.
2. Protected: Tata Communications (corporate), customers, third parties, quotes, numbers, legal text, URLs. Flagged rows stay unchanged until the user answers.
3. No rule = no change. When in doubt, flag it. Never guess an answer to a client question.
4. Fix through settings files (`02-inplace/colour-map.json`, `design.json`, the change map, `02-build/auto-config.json`) and rerun. Never hand-edit a PDF or HTML.
5. Palette, exact hex only: Royal `#003080`, Cobalt `#144CA7`, Azure `#00AAFF`, Grey `#717171` (body text on white), White. Logos and photos keep their colours.

Standing decisions: `rules/decisions.md` (grep it; don't read it whole). Design rules D1-D12: `.claude/skills/rebrand-design-qa/SKILL.md`.
In-place settings reference: `.claude/skills/rebrand-inplace/SKILL.md` § Step 2.

## Commands
```
node tools/job.mjs run <pdf...> [--colour-scope all|none] [--redesign 2,4]   # whole pipeline, batch scheduling included
node tools/job.mjs status                                                     # jobs/STATUS.md: state, outcomes, tokens, time
bash tools/inplace/run.sh <slug> vN        # in-place build + automated checks (exit 1 = a check failed)
python -P -E tools/gates.py jobs/<slug> <pdf>   # delivery gate: portal / internal / visual, one exit code
python -P -E tools/inplace/design.py list <pdf>  # paint layers per page, to fill design.json
python -P -E tools/zoom.py jobs/<slug> <out.pdf> <page> <x0> <y0> <x1> <y1>   # source | output crop at 3x
```
Python is always `python -P -E`. Never read `extract.json`, raw PDFs, workbooks or job HTML (base64) whole.
