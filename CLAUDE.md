# TATA Communications PDF rebrand (new system; current plan: SYSTEM-PLAN.md)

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
    [--fresh]          # start these jobs again from intake (the only way to reset a job)
    [--continue]       # an escalated, needs_manual or delivered job goes on from its plan + fixed settings files (rebuild from v2, no intake/proofread/Look)
    [--scripts-only]   # scripts trial: no agent call, 0 tokens, nothing written to output/
node tools/job.mjs status                                                     # jobs/STATUS.md: state, outcomes, tokens, time
node tools/job.mjs light <pdf...> [--fresh]   # light redesign in the fixed template (tools/light/, role team/light-designer.md);
                                       # ALWAYS asks first: writes <pdf>.light.json + LIGHT-QUESTIONS.md and builds nothing until
                                       # the user sets "go": true there. Never start it, or set "go", without the user's answer.
                                       # The footer is never changed without asking: "footer" ("strip" = kept as a Royal strip
                                       # across the bottom like the source, or "line") is a required answer in the same file.
                                       # Output: output/<slug>/<name> - light.pdf (+ LIGHT-QA.md) beside the files there
node tools/job.mjs learn <job...>      # what was changed after the system's build (build in jobs/ vs the file in output/), 0 tokens
node tools/job.mjs regress [job...] [--accept]   # scripts-only builds of finished PDFs vs their targets -> jobs/REGRESS.md;
                                       # run once before a commit of tool changes, never around each edit and never as part of a
                                       # job; while fixing one PDF: `regress <slug>` only. exit 1 = a PDF got worse; --accept saves the baseline
bash tools/inplace/run.sh <slug> vN        # in-place build + automated checks (exit 1 = a check failed)
python -P -E tools/gates.py jobs/<slug> <pdf>   # delivery gate: portal / internal / visual, one exit code
python -P -E tools/inplace/design.py list <pdf> [page...]  # paint layers per page, to fill design.json
python -P -E tools/zoom.py jobs/<slug> <out.pdf> <page> <x0> <y0> <x1> <y1>   # source | output crop at 3x
```
Job endings: `delivered` (final file), `needs_answer` (file "- WAITING FOR ANSWERS": client questions go in `<pdf>.answers.json`,
design decisions in `<pdf>.notes.md`, then rerun with `--fresh`), `paused` (Claude usage limit: run the same command again
after the reset, the job resumes at its step), `escalated` (file "- NOT FINAL"). A finished PDF is never redone without `--fresh`.
Flow (simple, user 2026-12-08): scripts + proofreader → content check → design scripts + Look → one check (nomenclature,
colours, layout only) → at most one repair build → script gates → delivery; remaining design remarks go in QA.md, they do not
block. A file stops only for lost or added content, a legacy name left in, a broken link/font or a PDF Acrobat cannot show;
a leftover contrast / text-palette / overlap gate and a logo-like colour are remarks, not stops or questions. Pages are rebuilt in HTML only when ordered with `--redesign`.
Batches run up to 6 light + 3 heavy jobs at once.
Python is always `python -P -E`. Never read `extract.json`, raw PDFs, workbooks or job HTML (base64) whole.

## Folders (user 2026-12-04: one output place, no empty or duplicate folders)
- `output/<slug>/`: the deliverable, written only by `job.mjs` (final PDF, CHANGE-LOG.md, QA.md; a file that is
  not final is named "- NOT FINAL" / "- WAITING FOR ANSWERS" with OPEN-ITEMS.md).
- `jobs/<slug>/`: working files only. Layout: `00-source 01-analysis 02-inplace 05-qa logs` (+ `02-build 03-build
  04-assembly` only for HTML-rebuilt pages), `approved-change-map.md CHANGE-LOG.md job.json`. A folder exists only
  when a file is in it; the pipeline removes step files and empty folders when a job ends.
- The user edits files in `output/` (Acrobat, other tools) and files folders into sub-folders (`output/Cloud/<slug>`).
  Those files are the targets (SYSTEM-PLAN.md). `job.mjs` never replaces a file it did not write: a new build is
  written beside it as "<name> (system vN).pdf". Targets can be overridden in `tests/targets.json` {slug: path}.
- Never copy, reset, move or delete job or output folders by hand: rerun the pipeline (`--fresh` to start over).
- Live agent logs while a job runs: `jobs/<slug>/logs/<role>.log`.
