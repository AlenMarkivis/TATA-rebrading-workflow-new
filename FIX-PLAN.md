# Fix plan: delivered, on-brand PDFs, fast and within budget

**Date:** 2026-12-04. **Status:** draft, waiting for approval. Nothing is changed until it is approved.

**What happened:** two runs on 3 new PDFs (11:52 and 12:44) took 9 and 8 minutes and used about 1.9M and 2.4M tokens. Neither delivered a single file.

## Targets (how we judge the fix)

**The bar is the previous workflows' result:** the final file delivered, right first time (minor issues at most), in about 30 minutes for a 5-6 page document. The new system must match that, at a fraction of the cost: 8-12M tokens per PDF before.

| | Target | Previous workflows | Today |
|---|---|---|---|
| **Quality** | The **final** PDF is delivered: all automated gates pass, Opus QA has no critical or major findings, golden rules unchanged. Minor findings at most, listed in the change log. | final file, minor or no issues | 0 of 6 runs delivered |
| **Time** | Final file ≤ 18 min for a 5-6 page PDF (≥ 40 % faster than before); jobs run in parallel, so a batch of 3 such PDFs ≤ 25 min | ~30 min for a 5-6 page PDF | 8-9 min per run, but nothing final, plus a 43 min restart |
| **Spend** | ≤ 1.5M tokens per PDF (≥ 70 % below before); hard cap 3M per PDF | 8-12M | 0.4-1.3M per PDF, wasted |

The only thing allowed to hold a file back is an **open client question** (golden rule 2). Anything else that blocks delivery is a workflow bug and gets fixed in the scripts.

## Why nothing was delivered (from the logs)

| # | Cause | Evidence | Kind |
|---|---|---|---|
| 1 | **Script bugs reached the agents.** The builder can't fix a script bug through settings, so it spends its whole round and fails. | atmanirbharta p6: the answered row "Vayu → Cloud" was not applied, so "Tata Communications Vayu" stayed. vayu-hackathon: a source link (`…/cloud-ai/ai-studio`) is missing in the output, probably removed by today's new font-swap redaction. | bug |
| 2 | **The repair round is open-ended and expensive.** The Opus builder gets "fix these gates", has no knob for some of them, and hits the turn limit. | 3 builder rounds of 21 turns each hit max turns, at 541-664k tokens each, with 0 gates fixed. | design |
| 3 | **Triage sends every page in-place.** Pages with off-brand artwork (loti's navy-to-orange footer image, black social icons) can't be fixed in-place, so QA then fails them. | Triage: 6/4/5 T0, 0 T2. loti QA: 3 major findings, all artwork. | design |
| 4 | **All or nothing.** One open item holds back the whole PDF, so you get nothing to look at. | 6 of 6 runs ended "escalated" or "needs_manual". | design |
| 5 | **The advisor spends Opus tokens confirming colours.** | 161-260k tokens per job, mostly colour rows the rules already decide. | spend |
| 6 | **No real cap.** | Token cap is 10M per job; the QC limit is 20. | spend |
| 7 | **Manual restarts and copies outside the pipeline.** | 43 min idle, job folders copied into `output/`, earlier results deleted. | process |

## Fixes, in order

### Phase 1: scripts catch what agents can't fix (no agent tokens)
1. **Fix the two bugs.** Make answered rows apply (atmanirbharta p6 "Vayu"). Keep links through every redaction step: font swap, text edit and contrast fix must re-add any link they remove. Add a check after each step: links in = links out.
2. **Turn recurring QA findings into script rules.** These are the same kind of fix as today's design fixes (#41-51 in TEST-REPORT.md):
   - **Social icons:** Royal rounded tiles with white glyphs (D1).
   - **Decorative off-palette images** (gradients, textures, footer bands; not photos): map to a Royal→Azure duotone. Photos are kept, detected by natural colour spread.
   - **Overlapping link areas:** fix the dedupe so the D12 gate can't fail after a build.
3. **Triage routes artwork-heavy pages to the HTML rebuild (T2)** when the in-place tools can't make them on-brand: a large off-palette image that isn't a photo, or a page-wide off-palette gradient. Text and colours stay in-place on every other page, and `assemble.py` merges the result (your "edit in the PDF, rebuild visuals in HTML, merge" idea, which the workflow already supports).
4. **Unknown names become questions at intake.** Any legacy brand word not in the name map becomes a client question in the first minute. The build continues with the source wording (golden rule 2). It never becomes a gate failure for a builder.

### Phase 2: agents only where they add quality
5. **"No knob, no agent."** Before calling the builder, the script maps each failing gate or finding to a settings file it can change:
   - If every item has a settings knob, call the builder, on Sonnet, with only those items and the knob for each, max 10 turns.
   - If an item has no knob, don't call an agent. It goes to the open list.
   - Opus 4.8 is used only for serious design findings, as now, with the same 10-turn limit.
6. **The advisor runs only for real decisions:** fit options, tier changes, design doubts. Colours are decided by `rules/decisions.md` and the colour map. This saves about 200k tokens per job.
7. **Opus QA stays,** once per PDF, with one recheck after a repair. This is the quality bar and doesn't change.
8. **Real caps:**
   - 3M tokens per PDF;
   - a time budget of 18 min per 5-6 page PDF, scaled by page count;
   - QC runs per batch decided as now (1-20).

   At a cap, the job stops and the safety net (item 9) applies.

### Phase 3: final file in one place, progress visible
9. **The normal result is the final file** in `output/<slug>/`: the PDF, its change log, and any minor QA notes.
   - **Open client questions:** the file waits with the questions listed (golden rule 2), and the job resumes as soon as you answer.
   - **Safety net only:** if a job still can't pass after its repair round, its best build goes to `output/<slug>/` marked **not final**, with the exact failing items, so you are never left with nothing. Every such case counts as a workflow bug to fix in the scripts, not a normal outcome.
10. **Folder discipline: no empty or duplicate folders.**
    - A folder is created only when a file is written into it. Nothing is made "just in case", so the 3 unused template folders (`02-build/assets`, `03-qc1`, `05-final`) go.
    - The job folder has one fixed layout, documented in CLAUDE.md:
      - `00-source`, `01-analysis`, `02-inplace` and `05-qa` are always there;
      - `03-build` and `04-assembly` exist only when a page needs the HTML rebuild;
      - `logs` holds the run logs.
    - At the end of every job, the pipeline removes any empty folder and any intermediate build files the final version doesn't need (older `vN-*.pdf` steps). It keeps the final build, its QA results and the logs.
    - QA fails a job if its folder doesn't match the layout, so drift is caught the same day.
11. **One output folder.**
    - `jobs/<slug>/` holds working files only.
    - `output/<slug>/` holds deliverables, written by the pipeline.
    - `delivery/` and the 3 unused job sub-folders go.
    - One line in CLAUDE.md: never copy, reset or delete job or output folders by hand; rerun the pipeline.
12. **Live logs.** Each agent writes its progress to `jobs/<slug>/logs/<role>.log` while it runs, so you can watch it in VS Code. No extra tokens.
13. **One command, no restarts.** `node tools/job.mjs run <pdfs>` runs to the end and prints one summary: what is final, what is waiting for your answer, and any safety-net file marked not final.

## How we prove it (before you spend on a pilot)

1. **Script-only run on all 6 PDFs** (the 3 from this morning plus the 3 new ones), with 0 agent tokens. Every gate the scripts own must pass. Every page is checked by eye against the source.
2. **One agent pilot on the 3 new PDFs**, with your go-ahead. It is measured against the targets table: time, tokens per PDF, QA findings, files in `output/`.
3. **Results go into TEST-REPORT.md.** Anything that misses a target is fixed in scripts before the next batch.

## What does not change
- The golden rules, the palette, the protected text, and "flag, never guess".
- The Opus QA bar, and the QC budget per batch (1-20).
- Sonnet for builds and Opus for QA. Opus 4.8 only for serious design issues.

## Before any of this starts
Only one session may change this project's workflow at a time. Since `git init`, another session has:
- made a commit;
- removed `FINAL-PLAN.md` and `TEST-REPORT.md` from the folder;
- left uncommitted edits in 9 tool files (`job.mjs`, `text_edit.py`, `automap.py`, `contrast_fix.py`, `recolor.py`, `embed_fonts.py`, `check-pdf.mjs`, `lib/pdf.mjs`, `rules/decisions.md`).

Those edits are reviewed and committed, or dropped, before Phase 1 begins.

## Effort and order
- **Phase 1** is the largest: script work, verified by the script-only run.
- **Phases 2 and 3** are smaller changes to `job.mjs`, `new-job.mjs`, `qa.py` and two role prompts.

No agent tokens are spent until step 2 of "How we prove it", and that step waits for your go-ahead.
