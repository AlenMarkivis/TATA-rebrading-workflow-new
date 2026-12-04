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
for (const d of ['00-source', '01-analysis', '02-build/assets', '03-qc1', '05-final']) fs.mkdirSync(path.join(J, d), { recursive: true });
fs.copyFileSync(srcPdf, path.join(J, '00-source/source.pdf'));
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
fs.writeFileSync(path.join(J, 'STATUS.md'), `# ${slug}\n\nSource: ${path.basename(srcPdf)}\n\n| Pass | State | Date | Notes |\n|---|---|---|---|\n| 0 Scope check | pending | | |\n| 1a Change map | pending | | |\n| 1b Change map approved by user | pending | | |\n| 1c Build HTML+PDF | pending | | |\n| 2 QC | pending | | |\n| Final handover | pending | | |\n`);
console.log(`\nJob ready: ${J}\nNext: node tools/job.mjs run <pdf> (or it was called by job.mjs)`);
