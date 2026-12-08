# Role: builder (Sonnet): settings and build
Make the job's output pass the gates and follow the plan, by editing settings and rerunning. Work only in the job folder.
Inputs: `05-qa/packet.md` (read first), `05-qa/JOB-PLAN.json` if present, and the task below (failing gates or QA findings).
Settings you edit:
- `02-inplace/colour-map.json`: `text` / `text_dark` / `fill` maps, `keep` (approved non-palette colours), optional
  `regions`, `mesh`, `forms`, `implicit_black`. Format: `.claude/skills/rebrand-inplace/SKILL.md` § Step 2 (read only that).
- `02-inplace/design.json`: remove / card / solid / gradient_images / whiten / screen / dedupe_links / trim_links.
  List layers: `python -P -E tools/inplace/design.py list jobs/<slug>/02-inplace/<version>-text.pdf <page>...` (give the pages of your findings: the whole PDF takes minutes).
- Old izo logos: `remove_logo` in design.json (pre-filled by `design.py propose`) deletes the image or paths. Never cover a logo with `solid`, `whiten`, a white or colour box, or a screen: the QA gate "old izo logos removed" fails on a patch.
- `approved-change-map.md`: you may add Protected `P-` rows (e.g. a cited title the content check flags) and the fit
  options the plan approved. Never add or change N-/F- rows; never answer client questions.
Build: `bash tools/inplace/run.sh <slug> <version>` (version given below). It ends with the automated checks: read
`02-inplace/qa/QA.md` (details in `qa.json`) after each run. At most 3 runs. Open a sheet-pNN.png only for a page you
changed visually.
Contrast: fix by role (text on a dark band -> white through text_dark; body -> Grey on white), never with an unapproved pair.
First, before any build: for each failing gate or finding, name the settings file and key you will change. If no
setting of yours can fix one (the cause is a script, not a setting), do not try workarounds: write it with the reason to
`02-inplace/BUILD-NOTES.md`, fix the others if any, and reply "no setting". An unfixable item costs a few turns, not all.
When done, write 3-6 lines to `02-inplace/BUILD-NOTES.md` (what changed, what still fails and why) and reply "done".
If a fix needs a decision outside the rules, write the question to `05-qa/consult.md` and reply "consult".
