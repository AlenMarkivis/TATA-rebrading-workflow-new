# System plan v2: simple, proven, 20 jobs at once

**Date:** 2026-12-07. **Status:** draft, waiting for approval. Nothing is changed until it is approved.
Replaces v1 of this file. Uses: jobs/STATUS.md, the code, the external review, the Antigravity plan, and a
comparison of your hand-edited output files with what the system delivered.

## 1. Reassessment: what is really true

### 1.1 The delivery rate is lower than the status table says
The table says 24 of 43 finished jobs were delivered (56 %). But 12 of those 24 delivered files were changed in
`output/` after delivery. Counting a file as right only if you did not have to touch it:

| | Jobs | Share of 43 |
|---|---|---|
| Delivered and left as it was | 12 | 28 % |
| Delivered, then corrected by hand | 12 | 28 % |
| Not final | 18 | 42 % |
| Waiting for answers | 1 | 2 % |

(A file counts as corrected when it differs from the build kept in `jobs/`. I did not open each one to confirm.)

**Update, same day (user):** nearly every file was corrected, the "not final" ones too, by hand, with other tools,
and again by the client team after sharing. The files were not renamed. So the untouched rate is close to 0 %, and
the corrected files are the only reliable record of what "right" looks like.

### 1.2 What you corrected by hand
From a page-by-page picture comparison of the 12 corrected files (and 8 corrected "not final" files):

| What changed | Seen in | Size of the change |
|---|---|---|
| Cover and band background pictures made blue (dark navy, purple or grey before) | Bajaj, NBFC p1/p14, Kotak all pages, InterGlobe p1/p8, GPUaaS, Evolving | 20-99 % of the page |
| Header picture or logo area, top right | Compute, Networking, AI-BFSI | 5-15 % |
| Grid or tile shapes deleted (hundreds of small shapes gone) | Evolving p4/p6, Bajaj p5, InterGlobe | whole bands |
| Small corner tabs, footer icons and buttons | InterGlobe p2-p6, NHA p7, KaaS footer, AI Cloud | under 1 % |
| Grey boxes and grey lines made white | TataCliq p3/p5, Pitti p1 | under 2 % |
| Text | one full stop (Bajaj p4) | none |

Two conclusions:
- **The text side works.** Names, wording, numbers and links needed almost no correction.
- **The design side fails on a short list of object types:** background pictures, logo areas, grids, buttons and
  icons, boxes. This is a small, nameable problem, not a general one.

### 1.3 Why the 18 were not final
| Cause | Jobs |
|---|---|
| The QA agent call died; no retry | 6 |
| A check failed that no setting can fix (protected text, a colour one step off, contrast) | 5 |
| Design defects | 5 |
| Time budget, HTML rebuild crash | 2 |

### 1.4 The checks do not prove the golden rules (external review, all confirmed in the code)
| # | Gap | Where |
|---|---|---|
| 1 | Text can be reordered and still pass: words are compared as a bag, order is checked only when a word is missing | `compare.mjs` step 3 |
| 2 | Visual QA passes on any valid file, even one with no findings list and no page coverage | `gates.py` line 126 |
| 3 | Every portal failure is sent to a repair agent, even when no setting can fix it | `job.mjs` KNOB |
| 4 | Job folders are named from the first 60 letters of the file name; two files can share one, and `--fresh` deletes it | `job.mjs` intake |
| 5 | A resumed job does not check that the source PDF and the rules are the ones it started with | `job.mjs` intake |
| 6 | Time and token caps are checked before an agent call, never during it (a 15-minute job ran 17) | `job.mjs` agent |
| 7 | **Delivery empties the output folder first.** A rerun deletes your hand edits. | `job.mjs` deliver |
| 8 | No test suite; 30 tool files changed without a commit, so no delivered PDF can be tied to a tool version | repo |

Item 7 matters today: the 8 batch-07c files in `output/` would be wiped by the rerun. I will not rerun anything
until that is fixed.

### 1.5 Too many questions, and unclear ones
- 49 of the 54 open questions are the same one: "Rename Kaleyra?"
- Design questions arrive after the job has run, in a file, in words ("stock banner with a near-black navy...").
- Each answer needs `--fresh`, so the job is paid for twice.
- Decisions conflict over time: on 2026-12-05 dark banners were "ask per job"; today they were "keep as source";
  your hand edits made most of them blue.

### 1.6 The process has grown complicated
Seven agent roles, an HTML rebuild route, three settings files per job, and a `design.py` of 2,092 lines in which
every detector was added after one PDF went wrong. Each fix for one PDF changes the result for all the others,
and nothing reruns the PDFs that were already right.

## 2. The simple process

```
1 READ      scripts   text, names, colours, and a list of every object on each page
2 LOOK      1 agent   sees each page once; names what each doubtful object is and what to do with it
3 ASK       you       one short list for the whole batch, before anything is built
4 BUILD     scripts   apply the changes; each change is checked and undone if it harms the page
5 CHECK     scripts + 1 agent   the checks prove the golden rules; QA looks at every page
6 DELIVER   scripts   a new file each time; your edits are never overwritten
```

A job that fails step 5 goes back to step 4 with a fixer agent, at most twice. Nothing else loops.

### Step 1: Read
As today, plus `01-analysis/objects.json`: every picture, shape, gradient and group on each page, with its box,
colours, stacking order, transparency, and a **role** where the rules are sure:

`photo · background picture · grid · logo · icon · social icon · button · card · divider · chart`

One function decides the role. Every later step reads it from the list; none decides again.

### Step 2: Look (new; replaces the advisor)
One Sonnet call per job. It gets each page as a picture with the doubtful objects numbered, and the standing
rules. It returns, per object, a role and one action from a fixed list:

`keep · delete · recolour to blue · plain Royal band · redraw as button · redraw as social tile · make white`

This is where visual intent enters, before the build, instead of being discovered by QA after it.
Anything it is not sure about becomes a question for step 3, with a picture.

**How it decides: by looking at results and at past examples, not by a colour rule.**

1. **Example library** (`reference/examples/`). `job.mjs learn` compares each corrected file with its source and
   saves, per changed object: the source crop, the final crop, the page around it, and the object's role. The
   corrected files you already have give the first few hundred examples at no token cost.
2. **Candidates, not verdicts.** For each design object the scripts render 2-4 finished treatments of the whole
   page, for example: as source, blue tones, plain Royal band, removed. The existing detectors in `design.py`
   become the makers of these candidates; they stop deciding.
3. **The Look agent picks by sight.** It sees the candidates side by side, with the 3-5 closest past examples
   (same role, similar colours, size and place on the page), and chooses the one a designer would have chosen
   for this page. It judges the rendered page, so a choice that looks wrong is visible before it is made.
4. **Unsure means ask, with pictures.** When no candidate is clearly best, the same candidates go to you in
   `QUESTIONS.md` as A / B / C. Your choice is saved as a new example, so the same doubt is not raised again.
5. **Hard limits stay hard.** Whatever is chosen must use the exact palette, leave the content, people's skin
   and hair, and third-party logos alone, and pass the checks in step 5. The agent chooses among allowed
   results; it cannot produce a result the rules forbid.

What this replaces: fixed thresholds such as "hue 165-190 is teal artwork" or "50 distinct colours is a photo".
Those stay only as hints for which candidates to render.

### Step 3: Ask (once per batch)
One file, `QUESTIONS.md`, in the batch folder, within the first minutes:

- **One question per subject, not per place:** "Kaleyra (company name, 49 places in 4 files): keep / rename to ___".
- **Design questions show a small picture** of the object and offer 2-3 choices with the recommended one first.
- **Every answer becomes a standing rule** in `rules/decisions.md` unless you mark it "this file only". A question
  answered once is never asked again.
- Jobs with no question do not wait. Jobs with a question are built with the safe default and finish as soon as
  you answer: the job resumes at step 4, with no `--fresh` and no second full QA.
- Off-palette graphic colours are no longer asked (standing rule: graphics are blue only).

### Step 4: Build
Text, names and colours as today. Design through a small set of object operations, the same ones Acrobat gives you:

`delete · recolour · replace with vector · move · set text colour · remove blend`

- **Buttons and social icons are drawn as vectors,** never painted into a picture. Vectors cannot pixelate.
- **Grids are deleted as objects.**
- **After a logo is removed,** the footer or header is realigned by one general step.
- **Every operation is rendered before and after.** It is undone if it changes anything outside its own box,
  leaves a flat box that was not there, or alters a photo. This is what stops grey boxes and recoloured photos.

### Step 5: Check
Text checks, fixed so they prove the rules:
- word **order** is compared on every page, not only the word count;
- protected text is an accepted exception in the portal check, listed in QA.md;
- text colours within 2 steps of a palette colour are snapped to it by the build.

Visual checks on the final PDF, each giving page, box and detail:

| Check | Catches |
|---|---|
| Flat box that is not in the source | grey boxes, patches where a logo was |
| Repeating square tiles on bands and covers | grid left behind |
| Resolution of anything the build drew or changed, under 150 dpi | pixelated buttons and icons |
| Social row: equal squares, one baseline; "Contact us" on dark is a white tile | uneven icons and buttons |
| Cards on a page share fill, outline and corner radius | container defects |
| Footer text, button and icons line up with the page margin | alignment |
| Contrast, measured on busy backgrounds too | unreadable text on dark or photo backgrounds |
| Photos against the source | tinted or recoloured photos |
| Large picture whose main colour is outside the palette | off-brand backgrounds |

QA agent (Opus), once per job:
- its file must cover every page and name an object from the list for each finding, or the run does not count;
- the old findings file is removed before a recheck;
- a failed call is retried once; a usage limit pauses the job.

### Step 6: Deliver
- The job folder is named from the file name plus a short code from the file's content, so two files never share one.
- A resumed job checks the source file and the rules against what it recorded; a mismatch restarts it cleanly.
- **Output is versioned.** If the file in `output/` is not the one the system wrote, it is yours: it is kept, and
  the new file is written beside it with the next version number.
- `job.mjs learn <slug>`: compares your corrected file with the system's and lists what you changed, by object.
  The result joins the test set (section 4).

## 3. Agents: seven roles become three

| Agent | Model | When | Replaces |
|---|---|---|---|
| Look | Sonnet | once per job | advisor, and most of QA's design findings |
| Check | Opus | once per job, plus a recheck of changed pages only | QA, recheck |
| Fix | Sonnet, then Opus on the second try | only when step 5 fails and the finding names an object or a setting | builder, patcher |

- The fixer uses the same object operations, so each thing it tries is checked and undone automatically.
- A finding nothing can fix is not sent to an agent. It goes to `jobs/TOOL-GAPS.md`, the file is delivered "not
  final" with the exact reason, and the gap is fixed in the scripts after the batch.
- The HTML rebuild stops being automatic. It stays available by hand with `--redesign`.
  Decided (user, 2026-12-07): it returns as an automatic last resort only if the pilot shows pages the in-place
  operations cannot fix.
- The time and token caps stop an agent call while it runs.

## 4. Test set: the end of recurring issues

`node tools/job.mjs regress`, 0 tokens: runs the scripts on every finished PDF and compares each page with its
target. A tool change is accepted only when the run is clean, or every difference is an intended improvement.

- Targets: the 12 untouched delivered files, and **your 12 corrected files** (your version is the target).
- `tests/`: one small test each for reordered text, an empty QA file, a changed source on resume, and two files
  with the same first 60 letters.
- Tools are committed before every batch, and `job.json` records the commit, so each PDF is tied to a tool version.

## 5. Twenty jobs at once

1. Steps 1 and 2 run for the whole batch first: scripts on all CPU cores, Look calls 10 at a time.
2. `QUESTIONS.md` is ready within about 5 minutes; jobs without questions carry on to the end.
3. Agent calls run up to 10 at once, down from 6 light + 3 heavy; the number drops by itself on a rate limit.
4. One summary: final, waiting for an answer, not final with the reason.

Estimate, to be measured in the pilot: 20 PDFs of 4-8 pages in 30-40 minutes.

## 6. Tokens

| | Today | Planned |
|---|---|---|
| Look | none (advisor: 160-260k when it runs) | 40-80k per job |
| Check | about 200-300k | the same |
| Repair rounds that fix nothing | 0.2-0.6M each, in 7 jobs | removed |
| Second full run after an answer | a whole job again | removed |
| Average per delivered job | about 0.5M | 0.5-0.6M |

Inside the 20 % you allow. The spend moves from failed rounds to looking before building.

## 7. Order of work

| Phase | What | Tokens | Proof |
|---|---|---|---|
| 0 Safety | Commit. Versioned output that keeps your edits. Unique job folders. Resume checks. `learn` and `regress` with the 24 targets. | 0 | your 12 corrected files are safe and are the targets |
| 1 Honest checks | Section 1.4 items 1-3 and 6; protected text accepted; colour snap; retry; `QUESTIONS.md`; resume on answer | 0 | the new tests pass; the 11 plumbing failures pass a scripts-only run |
| 2 Objects | Object list, roles, operations with undo, visual checks | 0 | the checks flag what you corrected by hand; regress clean |
| 3 Design fixes | Vector buttons and icons, grid delete, realign, background pictures by rule | 0 | scripts-only output matches your corrected files on those objects |
| 4 Agents | Look, Check with evidence, Fix; old roles removed | pilot, 5 new PDFs | untouched-delivery rate measured |
| 5 Scale | Batch scheduling | pilot, 20 new PDFs | time and tokens against sections 5 and 6 |

The target for the pilots is the untouched-delivery rate (28 % today), not the "delivered" count.

## 8. Compared with v1 of this plan and the Antigravity plan

- **Kept:** the object list, operations with undo, the visual checks, the test set (v1); the busy-background contrast
  check, the classification guard and the general footer realign (Antigravity).
- **Changed from v1:** the vision call moves before the build and replaces the advisor; six agents become three;
  the HTML rebuild leaves the automatic path; the eight integrity gaps come first; your corrected files become
  the targets.
- **Not taken from Antigravity:** higher-resolution pixel tiles (vectors instead) and more guards inside each
  detector (one role function instead).

## 9. What I need from you

1. **The final versions.** Put every file as it was finally sent or approved (your edits, other tools' edits, the
   team's edits) in one folder, with the original file names. They become the example library and the test targets.
   Where the latest version is the one in `output/`, say so and I use that.
2. **Answered:** "Kaleyra" as a company name becomes "Tata Communications Customer Interaction Platform"
   (recorded in `rules/decisions.md`; the name map is updated in phase 1).
3. **Dark background pictures:** no rule is needed now; the examples decide. Your corrections made most of them blue.
4. **Go-ahead for phases 0-3** (no tokens), and for a commit of the current tools as the baseline.
5. **One session at a time changes the tools** while this runs.

## 10. Evidence: corrections the user described (2026-12-07), 14 files

| Correction | Files | Count |
|---|---|---|
| Background grid, mosaic or line pattern removed | NBFC, Unified Cloud, InterGlobe, AI Cloud Unified, AI Studio, Kotak, Prometheus (diagonal lines), GPUaaS | 8 |
| Footer band, Contact us button or social icons fixed | NBFC, NHA, Unified Cloud, Kubernetes, InterGlobe, GPU datasheet, AI Cloud Unified, AI Studio | 8 |
| Dark, orange or warm picture or overlay made blue | NBFC, InterGlobe, Kotak, GPU datasheet | 4 |
| Cover picture replaced or regenerated | InterGlobe, AI-BFSI | 2 |
| Grey shadow boxes removed, container outlines added | Bajaj | 1 |
| Headings on dark made white, text fixed | GPUaaS | 1 |
| Palette, logo alignment, US English | airline-use-case | 1 |

Latest versions held in `_clean.pdf` copies: AI Cloud Unified, Prometheus.
The first five (NBFC, NHA, Unified Cloud, Kubernetes, InterGlobe) were fixed through `design.json` and rebuild from source.

Open point: some accepted corrections use colours outside the 5-colour palette (footer bands #001E56 and #011841,
container outline #7FB8EE). Either these are to be snapped to the palette, or the palette rule needs named exceptions.
