#!/usr/bin/env node
// Creates a job folder for one PDF and runs the Pass-1 automated analysis.
// Usage: node tools/new-job.mjs "<path to source.pdf>" [slug]
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { ROOT } from './lib/common.mjs';

const [srcPdf, slugArg] = process.argv.slice(2);
if (!srcPdf || !fs.existsSync(srcPdf)) { console.error('Usage: new-job.mjs <source.pdf> [slug]'); process.exit(1); }
const slug = slugArg || path.basename(srcPdf, '.pdf').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
const J = path.join(ROOT, 'jobs', slug);
if (fs.existsSync(J)) { console.error(`Job already exists: ${J}`); process.exit(1); }
// a folder only where a file is written now (user 2026-12-04: no empty folders); each step makes its own when it writes
fs.mkdirSync(path.join(J, '00-source'), { recursive: true });
fs.copyFileSync(srcPdf, path.join(J, '00-source/source.pdf'));
// a source with unreadable objects (vayu-edge-brief 2026-12-07: "cannot find object in xref (861 0 R)") crashed every
// whole-file scan in recolor.py/design.py: rewritten once without the dead objects; a clean source stays byte-identical
const fix = execFileSync('python', ['-P', '-E', '-c', `import sys, pymupdf
d = pymupdf.open(sys.argv[1]); bad = 0
for x in range(1, d.xref_length()):
    try: d.xref_object(x)
    except Exception: bad += 1
if bad: d.save(sys.argv[1] + '.tmp', garbage=3, deflate=True); print(bad)`, path.join(J, '00-source/source.pdf')], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim();
if (fix) { fs.renameSync(path.join(J, '00-source/source.pdf.tmp'), path.join(J, '00-source/source.pdf')); console.log(`source: ${fix} unreadable object(s) dropped (garbage-collected save)`); }
// Figma Type3 text with empty text-map entries reads as wrong letters (mobile-first-guide 2026-12-08): repaired in the
// job's copy before anything reads the text; the page picture is not touched and other sources stay byte-identical
console.log(execFileSync('python', ['-P', '-E', path.join(ROOT, 'tools/inplace/fix_tounicode.py'), path.join(J, '00-source/source.pdf')], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim());
fs.writeFileSync(path.join(J, '00-source/ORIGINAL-NAME.txt'), path.basename(srcPdf) + '\n');
for (const t of ['approved-change-map.md', 'CHANGE-LOG.md']) fs.copyFileSync(path.join(ROOT, 'templates', t), path.join(J, t));
const run = (s, args) => execFileSync('node', [path.join(ROOT, 'tools', s), ...args], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
const SRC = path.join(J, '00-source/source.pdf'), AN = path.join(J, '01-analysis/source');
try { console.log(run('extract.mjs', [SRC, AN, '--render', '--scale', '1'])); }
catch { // the Node canvas crashes on some PDFs (native V8 abort): extract text only, render the pages in Chrome instead
  console.log(run('extract.mjs', [SRC, AN]));
  console.log(run('render-chrome.mjs', [SRC, path.join(AN, 'pages'), '--scale', '1']) + ' (Node render crashed; Chrome render used)');
}
console.log(run('scan.mjs', [path.join(J, '01-analysis/source/extract.json'), path.join(J, '01-analysis/scan-candidates.md')]));
console.log(`\nJob ready: ${J}\nNext: node tools/job.mjs run <pdf> (or it was called by job.mjs)`);
