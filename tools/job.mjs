#!/usr/bin/env node
// Coordinator (FINAL-PLAN §5): runs each PDF through the pipeline with scripts and short role calls. No chat session.
//   node tools/job.mjs run <pdf...> [--colour-scope all|none] [--redesign 2,4] [--qc-limit N (1-20; default: set per batch)]
//        [--fresh: start the jobs again from intake] [--scripts-only: scripts trial, no agent call, nothing to output/]
//   node tools/job.mjs light <pdf...> [--fresh]   (light redesign in the fixed template; asks the user first: <pdf>.light.json)
//   node tools/job.mjs status
// Per job: intake -> proofread (Sonnet x1) -> auto build v1 -> scripts plan + advisor (Opus, if decisions) -> script v2
// -> [builder rounds until the gates pass] -> QA (Opus) -> [repair QA findings -> gates -> recheck (Opus), until none open] -> deliver / ask.
// Loops, not a fixed number of rounds (user 2026-12-04). Stops enforced here, not by agents: a round that fixes nothing
// (the job reports its blocker), 3M tokens and 3 min per page per job, QC runs (QA + recheck) across the whole run <= --qc-limit.
// State, usage and timings: jobs/<slug>/job.json.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const JOBS = path.join(ROOT, 'jobs');
// caps (FIX-PLAN 2026-12-04): 3M tokens per PDF; time budget 3 min per page (18 min for a 5-6 page PDF, user's bar
// was ~30 min); at a cap the job stops and its best build goes to output/ marked NOT FINAL
const CFG = { models: { sonnet: 'claude-sonnet-5-5', opus: 'claude-opus-5-5', design: 'claude-opus-4-8' }, tokenCap: +process.env.TATA_TOKEN_CAP || 3_000_000 /* env: one job past the cap, only when the user says so */, htmlRebuild: false,
  // the simple flow (user 2026-12-08): content by scripts + proofreader -> content check -> design by scripts + Look ->
  // one Check call -> at most one repair build -> script gates -> delivery. No advisor call, no recheck call, no repair
  // loops. A file whose content gates pass is delivered; design remarks left over go with it as a list (QA.md), they
  // do not hold it back. Only content faults and open client questions do.
  simple: true, buildMins: 20, maxBudget: 60, callMins: 6 /* one agent call: the longest good one took 2 min; a recheck hung for 17 (Retail 2026-12-08) */, callCap: { proofreader: 100_000, look: 250_000, advisor: 300_000, builder: 400_000, recheck: 350_000, 'light-designer': 3_000_000 /* renders and looks at every page a few times */, qa: 1_300_000 /* globalrapide 2026-12-10: two QA calls stopped at 1.21M and 1.17M of 1.17M (14 pages) */ } /* a runaway stop, not a budget: for a PDF of up to 12 pages, more in proportion (batch 2026-12-08: tighter fixed caps cut off five working calls) */, minPerPage: 1.7 /* user 2026-12-08: about 10 minutes for a 6-page document */, minBudget: 10 /* user 2026-12-05: 1-2 page PDFs ran out at 3-6 min */, builderTurns: 14 /* retail 2026-12-07: 10 ran out before any setting changed */, qcLimit: 20, wide: Math.max(1, Math.min(8, Math.floor(os.cpus().length / 2))), narrow: 3 };
const OUT = path.join(ROOT, 'output');
const PY = ['python', '-P', '-E'];
// Windows: npm installs claude as a .cmd shim, which spawn() can't run without a shell
const CLAUDE = process.platform === 'win32' ? path.join(process.env.APPDATA || '', 'npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe') : 'claude';
const NOMCP = path.join(JOBS, '.nomcp.json');
const mdCell = (t) => String(t ?? '').replace(/\|/g, '/').replace(/\n/g, ' ');
const rel = (p) => path.relative(ROOT, p).replaceAll('\\', '/');
const read = (f, d = null) => (fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : d);
const readJ = (f, d = null) => (fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : d);
const writeJ = (f, o) => fs.writeFileSync(f, JSON.stringify(o, null, 1));

function sh(cmd, args, { input, ok = [0], onLine, killAfterMs } = {}) {
  return new Promise((res) => {
    // an agent's long command (a render under load) must run in the foreground: in -p nothing reports a background task
    // back, and the call waited until it was stopped (light batch 2026-12-18: cdn, kaleyra-tx-hub silent for 30+ min)
    const env = cmd === 'claude' ? { ...process.env, BASH_DEFAULT_TIMEOUT_MS: '600000', BASH_MAX_TIMEOUT_MS: '900000', CLAUDE_CODE_DISABLE_BACKGROUND_TASKS: '1' } : process.env;
    const p = spawn(cmd === 'claude' ? CLAUDE : cmd, args, { cwd: ROOT, windowsHide: true, env });
    p.on('error', (e) => res({ code: -1, out: '', err: String(e), ok: false }));
    let out = '', err = '', buf = '', late = false;
    // the whole tree on Windows (globalrapide 2026-12-10: a stopped QA call left its `design.py list` running for 10+ min,
    // holding v2-text.pdf, and the next builds silently kept the old v2)
    const stop = () => { if (process.platform === 'win32' && p.pid) spawnSync('taskkill', ['/F', '/T', '/PID', String(p.pid)], { windowsHide: true }); else p.kill(); };
    p.stdout.on('data', (d) => {
      out += d;
      if (onLine) { buf += d; const ls = buf.split('\n'); buf = ls.pop(); for (const l of ls) if (l.trim() && onLine(l) === 'stop' && !late) { late = 'cap'; stop(); } }
    });
    p.stderr.on('data', (d) => (err += d));
    if (input != null) { p.stdin.write(input); p.stdin.end(); }
    const t = killAfterMs ? setTimeout(() => { late = true; stop(); }, killAfterMs) : null;
    p.on('close', (code) => { clearTimeout(t); res({ code, out, err, ok: ok.includes(code), late }); });
  });
}
const py = (...a) => sh(PY[0], [...PY.slice(1), ...a]);
// one in-place build; a crash is named in the job's log (regress 2026-12-07: two builds made no PDF and the log said nothing)
async function buildSh(job, v) {
  // an older build of this version must not pass for this one (globalrapide 2026-12-10: run.sh failed on a locked
  // v2-text.pdf and yesterday's v2 was checked as the new build)
  try { fs.rmSync(path.join(job.dir, `02-inplace/${v}.pdf`), { force: true }); }
  catch (e) { throw Object.assign(new Error(`${v} build: the old ${v}.pdf cannot be replaced (${e.code}; another process holds it)`), { escalate: true }); }
  // a script build takes about 35 s; a hung one (2026-12-07/08: up to 41 min) is stopped, never waited for
  const r = await sh('bash', ['tools/inplace/run.sh', job.slug, v], { killAfterMs: CFG.buildMins * 60_000 });
  if (r.late) log(job, `${v} build stopped after ${CFG.buildMins} min (hung script)`);
  if (!fs.existsSync(path.join(job.dir, `02-inplace/${v}.pdf`))) log(job, `${v} build error: ${(r.err || r.out).trim().split('\n').slice(-4).join(' | ').slice(0, 700)}`);
  return r;
}

// ---------- QC run counter (global for this run: the user's safety limit)
let qcRuns = 0;
const QCF = path.join(JOBS, 'QC-RUNS.json');
function takeQcRun(job, kind) {
  const log = readJ(QCF, { runs: [] });
  if (qcRuns >= CFG.qcLimit) return false;
  qcRuns++; log.limit = CFG.qcLimit; log.count = qcRuns; log.runs.push({ job: job.slug, kind, at: new Date().toISOString() }); writeJ(QCF, log);
  return true;
}

// ---------- one role call: lean flags (no user plugins, hooks, MCP servers or skills: ~4k instead of ~45k fixed tokens)
let LIMIT = '';   // set when Claude reports the account's usage limit: every job pauses before its next agent call
async function agent(job, role, task, { model, tools, turns }) {
  if (LIMIT) throw Object.assign(new Error(LIMIT), { pause: true });
  // this run's tokens only (a --continue run is not charged for the runs before it), and 0.25M a page above 12 pages
  // (ccaas-survey 2026-12-09: 15 pages stopped at 3M over three runs)
  const used = job.meta.tokens_total || 0, jobCap = Math.max(CFG.tokenCap, 250_000 * job.meta.pages.length), mine = used - (job.meta.tokens_run_start || 0);
  if (mine >= jobCap) throw Object.assign(new Error(`token cap ${(jobCap / 1e6).toFixed(2)}M reached (${(mine / 1e6).toFixed(2)}M this run)`), { escalate: true });
  // agent time only (user 2026-12-08: files were stopped by the clock while a script build hung or the machine was busy)
  // this run's calls only, like the token cap (ricoh 2026-12-09: a --continue stopped before QA on the earlier runs' 10 min)
  const mins = (job.meta.calls || []).slice(job.meta.calls_run_start || 0).reduce((t, c) => t + (c.seconds || 0), 0) / 60, budget = job.meta.light ? Math.max(45, 6 * job.meta.pages.length) /* light redesign: one long designer call that renders itself; 25 min stopped 4-page jobs (2026-12-18) */ : Math.min(CFG.maxBudget, Math.max(CFG.minBudget, CFG.minPerPage * job.meta.pages.length));   // about 600 PDFs to do: 10 min for up to 6 pages, 1.7 min a page above that, never over an hour
  if (mins >= budget) throw Object.assign(new Error(`time budget ${budget} min reached (${mins.toFixed(0)} min) before ${role}`), { escalate: true });
  // the user's notes for this PDF (<pdf>.notes.md beside the source), given to every role
  const notes = read(job.meta.source.path.replace(/\.pdf$/i, '.notes.md'));
  const prompt = [read(path.join(ROOT, 'team/common.md')), read(path.join(ROOT, `team/${role}.md`)), `# Task\nJob: ${rel(job.dir)}\n${task}`,
    ...(notes ? [`# User notes for this PDF (they override the defaults where they conflict)\n${notes}`] : [])].join('\n\n');
  const args = ['-p', '--model', CFG.models[model], '--output-format', 'stream-json', '--verbose', '--max-turns', String(turns), '--setting-sources', 'project',
    '--strict-mcp-config', '--mcp-config', NOMCP, '--disable-slash-commands', '--no-session-persistence', '--permission-mode', 'acceptEdits',
    '--tools', tools.length ? tools.map((t) => t.split('(')[0]).filter((v, i, a) => a.indexOf(v) === i).join(',') : '',
    ...(tools.length ? ['--allowedTools', tools.join(',')] : [])];
  const t0 = Date.now();
  // live log (user 2026-12-04: watch the agents in VS Code): every step the agent takes, as it happens, no extra tokens
  const lf = path.join(job.dir, 'logs', `${role}.log`); let d = null, live = 0; const seen = {}; const cap = Math.max((CFG.callCap[role] || 400_000) * Math.max(1, job.meta.pages.length / 12), +process.env.TATA_TOKEN_CAP || 0);   // the user's raised cap (TATA_TOKEN_CAP) covers the call too
  fs.appendFileSync(lf, `\n===== ${new Date().toISOString()} ${role} (${CFG.models[model]}, max ${turns} turns)\n`);
  const r = await sh('claude', args, { input: prompt, killAfterMs: Math.min(/patcher|light-designer/.test(role) ? Infinity : CFG.callMins * 60_000 /* a patcher runs builds inside its call */, Math.max(60_000, (budget - mins) * 60_000)), onLine: (l) => {
    let e; try { e = JSON.parse(l); } catch { return; }
    if (e.type === 'result') { d = e; return; }
    const u = e.type === 'assistant' && e.message?.usage;
    // one message arrives as several events (one per content block), each with the same usage: counted once per message id
    if (u) { seen[e.message.id || Object.keys(seen).length] = (u.input_tokens || 0) + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0) + (u.output_tokens || 0); live = Object.values(seen).reduce((x, y) => x + y, 0); }
    for (const c of (e.type === 'assistant' && e.message?.content) || []) {
      const s = c.type === 'text' ? c.text : c.type === 'tool_use' ? `> ${c.name} ${JSON.stringify(c.input).slice(0, 300)}` : '';
      if (s.trim()) fs.appendFileSync(lf, `[${new Date().toISOString().slice(11, 19)}] ${s.trim()}\n`);
    }
    if (live > cap) return 'stop';
  } });
  if (r.late === 'cap') {   // the call is counted and the job goes on: the caller sees a failed call (its round "fixed nothing" ends the job with the blocker)
    job.meta.calls.push({ role, model: CFG.models[model], turns: null, tokens: { total: live }, seconds: Math.round((Date.now() - t0) / 1000), ok: false, subtype: 'call token cap' }); job.meta.tokens_total = used + live; save(job);
    log(job, `${role} (${model}): stopped at the call token cap (${(live / 1000).toFixed(0)}k of ${cap / 1000}k)`); return { ok: false, text: 'call token cap' };
  }
  if (r.late) { job.meta.calls.push({ role, model: CFG.models[model], turns: null, tokens: { total: 0 }, seconds: Math.round((Date.now() - t0) / 1000), ok: false, subtype: 'time budget' }); save(job); throw Object.assign(new Error(`time budget ${budget} min reached during ${role} (the call was stopped)`), { escalate: true }); }
  if (!d) { const last = r.out.trim().split('\n').reverse().find((l) => l.includes('"type":"result"')); try { d = JSON.parse(last); } catch { d = { is_error: true, result: (r.err || r.out).slice(-500) }; } }
  const mu = Object.values(d.modelUsage || {});
  const sum = (k) => mu.reduce((s, m) => s + (m[k] || 0), 0);
  const tok = { input: sum('inputTokens'), cache_write: sum('cacheCreationInputTokens'), cache_read: sum('cacheReadInputTokens'), output: sum('outputTokens') };
  tok.total = tok.input + tok.cache_write + tok.cache_read + tok.output;
  const call = { role, model: CFG.models[model], turns: d.num_turns ?? null, tokens: tok, cost_usd: d.total_cost_usd ?? null, seconds: Math.round((Date.now() - t0) / 1000), ok: !d.is_error && r.code === 0, subtype: d.subtype };
  job.meta.calls.push(call); job.meta.tokens_total = used + tok.total; save(job);
  log(job, `${role} (${model}): ${call.turns} turns, ${(tok.total / 1000).toFixed(0)}k tokens, ${call.seconds}s${call.ok ? '' : ` ERROR ${d.subtype || ''} ${String(d.result || '').slice(0, 200)}`}`);
  if (!call.ok && /hit your .{0,40}limit|usage (?:credits|limit)|rate.?limit/i.test(String(d.result || ''))) {
    LIMIT = `Claude usage limit: ${String(d.result).slice(0, 160)}`; throw Object.assign(new Error(LIMIT), { pause: true });
  }
  return { ok: call.ok, text: String(d.result || '') };
}

// ---------- the user's answers: answers.json in the batch folder (every PDF in it: one question, one answer) with
// <pdf>.answers.json on top (that PDF only). rows / colours merge per key; design settings are per PDF.
function answersOf(pdf) {
  const b = readJ(path.join(path.dirname(pdf), 'answers.json'), {}), o = readJ(pdf.replace(/\.pdf$/i, '.answers.json'), {});
  const m = { ...o }; for (const k of ['rows', 'colours']) if (b[k] || o[k]) m[k] = { ...(b[k] || {}), ...(o[k] || {}) };
  return m;
}
const ansSha = (pdf) => crypto.createHash('md5').update(JSON.stringify(answersOf(pdf)) + (read(pdf.replace(/\.pdf$/i, '.notes.md')) || '')).digest('hex');
// One question file per batch folder, grouped by subject (49 of 54 open questions were "Rename Kaleyra?", 2026-12-07)
function questions(jobs) {
  const by = {};
  for (const j of jobs) (by[path.dirname(j.meta.source.path)] ||= []).push(j);
  for (const [dir, js] of Object.entries(by)) {
    const g = new Map();
    for (const j of js) for (const l of read(path.join(j.dir, 'approved-change-map.md'), '').split('\n').filter((x) => /^\| Q-\d+ .*\| OPEN/.test(x))) {
      const q = l.split('|')[3].trim(), col = q.match(/^Colour (#[0-9A-F]{6})/i)?.[1], name = q.match(/^Rename "([^"]+)"/)?.[1];
      const key = col ? `colour ${col.toUpperCase()}` : name ? `name ${name.toLowerCase()}` : q;
      const e = g.get(key) || g.set(key, { col, name, q, files: new Set(), ex: [], n: 0 }).get(key);
      e.n++; e.files.add(path.basename(j.meta.source.path)); if (e.ex.length < 2) e.ex.push(`${path.basename(j.meta.source.path)} ${q.match(/\((p\d+: ".*")\)/)?.[1] || ''}`);
    }
    const f = path.join(dir, 'QUESTIONS.md');
    // a new "Tata Communications X" name not on the client sheet: the file is delivered with it, the user confirms it here
    // (user 2026-12-09: "dont make it a blocker, ask me everytime")
    const off = new Map();
    for (const j of js) for (const l of read(path.join(j.dir, '02-inplace/qa/content-compare.md'), '').split('\n').filter((x) => x.includes('client list (asked)'))) {
      const c = l.split('|').map((x) => x.trim()); (off.get(c[4]) || off.set(c[4], []).get(c[4])).push(`${path.basename(j.meta.source.path)} p${c[3]}`);
    }
    if (!g.size && !off.size) { if (fs.existsSync(f)) fs.rmSync(f); continue; }
    const md = ['# Questions for this batch', '', 'Answer once in `answers.json` in this folder (it applies to every PDF here), then run the same command again:',
      'the waiting jobs continue from their build, nothing restarts. To answer for one PDF only, use `<pdf>.answers.json`.', '',
      '```json', '{ "rows": { "<old text>": "<new text, or the same text to keep it>" },', '  "colours": { "#RRGGBB": "#003080 | #144CA7 | #00AAFF | #717171 | keep" } }', '```', ''];
    let i = 0;
    for (const e of [...g.values()].sort((a, b) => b.n - a.n)) md.push(`## ${++i}. ${e.name ? `"${e.name}": keep it, or rename it to what?` : e.col ? `Colour ${e.col}: keep it, or which brand colour?` : e.q}`,
      `${e.n} place(s) in ${e.files.size} file(s). Until answered: left as in the source.`, ...e.ex.map((x) => `- e.g. ${x}`),
      `Answer: ${e.name ? `"rows": { "${e.name}": "..." }` : e.col ? `"colours": { "${e.col}": "..." }` : 'see the row in the job\'s change map'}`, '');
    if (off.size) md.push('## Names not on the client sheet (delivered with this name: confirm it or give another)', '',
      ...[...off].map(([n, w]) => `- "${n}": ${[...new Set(w)].join(', ')}. To change it: \`"rows": { "<old text>": "..." }\` and rerun with --fresh; nothing to keep it`), '');
    fs.writeFileSync(f, md.join('\n')); console.log(`questions: ${g.size + off.size} subject(s) for ${js.length} PDF(s) -> ${rel(f)}`);
  }
}

// ---------- job state
function save(job) { writeJ(path.join(job.dir, 'job.json'), job.meta); }
function log(job, msg) { const line = `[${new Date().toISOString().slice(11, 19)}] ${job.slug}: ${msg}`; console.log(line); fs.appendFileSync(path.join(job.dir, 'logs/coordinator.log'), line + '\n'); }
async function stage(job, name, fn) {
  if (job.meta.stages[name]?.done) return job.meta.stages[name].result;
  job.meta.current_stage = name; save(job);
  const t0 = Date.now(); const result = await fn();
  if (result === 'limit') return result; // stopped by the QC-run limit: not done, a later run with budget resumes here
  job.meta.stages[name] = { done: true, seconds: Math.round((Date.now() - t0) / 1000), result: result ?? null }; save(job);
  return result;
}

// ---------- intake (scripts only)
const FINISHED = ['delivered', 'escalated', 'needs_answer', 'needs_manual', 'failed'];
async function intake(pdf, opts) {
  const sha = crypto.createHash('sha256').update(fs.readFileSync(pdf)).digest('hex');
  const rules = crypto.createHash('sha256').update(read(path.join(ROOT, 'rules/auto-rules.json'))).digest('hex').slice(0, 12);
  let slug = (opts.regress ? 'regress-' : '') + path.basename(pdf, '.pdf').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
  let old = readJ(path.join(JOBS, slug, 'job.json'));
  const same = (a, b) => path.resolve(a).toLowerCase() === path.resolve(b).toLowerCase();
  // another PDF whose name shares the first 60 letters gets its own folder (review 2026-12-07: --fresh deleted the other's files)
  if (old?.source && old.source.sha256 !== sha && !same(old.source.path, pdf)) { slug = `${slug.slice(0, 51)}-${sha.slice(0, 8)}`; old = readJ(path.join(JOBS, slug, 'job.json')); }
  const dir = path.join(JOBS, slug);
  // an unfinished job resumes only on the source and rules it started with: its finished stages describe that input
  const stale = old && !FINISHED.includes(old.state) && old.state !== 'scripts-only' && (old.source?.sha256 !== sha || old.rule_set !== rules);
  if (stale) console.log(`${slug}: the source PDF or the rules changed since this job started; it starts again from intake`);
  const changed = !!old && old.source?.sha256 !== sha;
  // a fresh start is the pipeline's job, never a hand reset (FIX-PLAN item 11): --fresh, or a scripts-only trial
  // followed by a full run (its stages skipped the agents, so they must run again)
  // a job stopped inside intake has no finished intake stage to resume from: intake runs again
  if (fs.existsSync(dir) && (opts.fresh || opts.regress || stale || (old && !old.stages?.intake?.done) || (old?.scripts_only && !opts.scriptsOnly))) { fs.rmSync(dir, { recursive: true, force: true }); old = null; }
  const job = { slug, dir, meta: old, changed: changed && !!old };
  if (!job.meta) {
    const t0 = Date.now();
    if (!fs.existsSync(dir)) { const r = await sh('node', ['tools/new-job.mjs', pdf, slug]); if (r.code) throw new Error(`new-job failed: ${r.err || r.out}`); }
    for (const d of ['02-inplace', '05-qa', 'logs']) fs.mkdirSync(path.join(dir, d), { recursive: true });
    job.meta = { slug, source: { path: pdf, sha256: sha }, created: new Date().toISOString(),
      colour_scope: opts.colourScope, redesign: opts.redesign, features: { levels: {} }, rule_set: rules,
      state: 'running', stages: {}, repairs: { gate: 0, qa: 0 }, calls: [], tokens_total: 0, version: null, pages: [], scripts_only: !!opts.scriptsOnly };
    save(job);
    const steps = [['tools/inplace/automap.py', dir, '--force'], ['tools/inplace/grammar_scan.py', dir], ['tools/inplace/automap_colours.py', dir],
      ['tools/triage.py', dir, ...(opts.redesign.length ? ['--redesign', opts.redesign.join(',')] : [])]];
    for (const s of steps) { const r = await py(...s); if (r.code) throw new Error(`${s[0]} failed: ${(r.err || r.out).slice(-400)}`); log(job, r.out.trim().split('\n').pop()); }
    const design = path.join(dir, '02-inplace/design.json');
    if (!fs.existsSync(design)) writeJ(design, { dedupe_links: true, trim_links: true }); // design defaults (FINAL-PLAN step 4)
    const tri = readJ(path.join(dir, '01-analysis/triage.json'));
    job.meta.pages = tri.pages.map((p) => ({ page: p.page, tier: p.tier, confidence: p.confidence, reasons: p.reasons }));
    job.meta.fit_options = tri.fit_options || {};
    job.meta.stages.intake = { done: true, seconds: Math.round((Date.now() - t0) / 1000) };
    save(job);
  }
  return job;
}

// ---------- checks on the final (assembled) PDF
// pages rebuilt in HTML: only the ones the user ordered (--redesign) while the automatic rebuild is off (CFG.htmlRebuild)
// a rebuilt page with no text and no picture lost its content: stop (5g-roaming 2026-12-14: the patcher's page generator
// could not run, the page stayed an empty stub, and an image-only source gave the content gate no text to miss)
async function emptyT2(J, pages) {
  const r = await py('-c', 'import sys, pymupdf as f\nd = f.open(sys.argv[1])\nprint(",".join(str(n) for n in map(int, sys.argv[2].split(","))'
    + ' if not d[n-1].get_text().strip() and not d[n-1].get_images()))', path.join(J, '03-build/t2.pdf'), String(pages));
  const empty = r.out.trim();
  if (r.code || empty) throw Object.assign(new Error(r.code ? `T2 page check failed: ${r.err.slice(-200)}` : `HTML rebuild left page(s) ${empty} empty (no text, no picture)`), { escalate: true });
}
const t2Pages = (job) => job.meta.pages.filter((p) => p.tier === 'T2' && (CFG.htmlRebuild || (job.meta.redesign || []).includes(p.page))).map((p) => p.page);
async function finalPdf(job, v) {
  const inplace = path.join(job.dir, `02-inplace/${v}.pdf`);
  const pages = job.meta.stages.t2?.done ? t2Pages(job) : []; // before the T2 stage, check the in-place build alone
  if (!pages.length) return { pdf: inplace, qa: path.join(job.dir, '02-inplace/qa') };
  const out = path.join(job.dir, `04-assembly/${v}.pdf`);
  const r = await py('tools/assemble.py', job.dir, inplace, path.join(job.dir, '03-build/t2.pdf'), pages.join(','), out);
  if (r.code) throw new Error(`assemble failed: ${r.err || r.out}`);
  return { pdf: out, qa: path.join(job.dir, '04-assembly/qa') };
}
async function check(job, v) {
  const { pdf, qa } = await finalPdf(job, v);
  // a crashed build leaves no PDF: stop here, so the stale gates of the last build are not read as this one's and the
  // last good build stays the final one (Cavell/retail 2026-12-07: tidy then deleted v1 and nothing was delivered)
  if (!fs.existsSync(pdf)) throw Object.assign(new Error(`${v}: the build made no PDF (a script crashed: see logs/coordinator.log)`), { escalate: true });
  if (pdf.includes('04-assembly')) await py('tools/inplace/qa.py', job.dir, pdf, qa);
  await py('tools/gates.py', job.dir, pdf, qa);
  await py('tools/packet.py', job.dir, pdf, qa);
  const g = readJ(path.join(qa, 'gates.json'));
  job.meta.version = v; job.meta.final_pdf = rel(pdf); job.meta.outcomes = { portal: g.portal.status, internal: g.internal.status, visual: g.visual.status };
  // what a repair can fix: every failing gate except open client questions; portal findings that come from Flagged rows
  g.fixable = g.internal.gates.filter((x) => x.status === 'fail' && x.name !== 'flagged items answered');
  if (g.portal.status === 'fail' && g.portal.blocking.some((b) => !b.expected && !b.accepted)) g.fixable.push({ name: 'portal', detail: g.portal.blocking.filter((b) => !b.expected && !b.accepted).map((b) => `${b.severity} ${b.rule} p${b.page}: ${b.message}`).join('; ') });
  save(job); log(job, `${v}: portal ${g.portal.status}, internal ${g.internal.status}, visual ${g.visual.status}, fixable ${g.fixable.length}`);
  return g;
}
const failText = (g) => g.fixable.map((x) => `- ${x.name}: ${x.detail}`).join('\n');
// gates a settings file can fix (change map, colour-map.json, design.json); the rest are tool bugs, not builder work
// portal is not here (review 2026-12-07): a legacy name left in the file needs a change-map row, which only the scripts and
// the user may write; 3 repair rounds on portal failures fixed nothing
const KNOB = /^(content|contrast|text palette|overlap|link areas|old izo)/i;
// QA findings with a settings route (team/qa.md fix_via); "user" waits for an answer, anything else is a tool bug
// design gates that do not stop a delivery in the simple flow (user 2026-12-08: one leftover item is a remark in QA.md,
// not a rerun); lost content, a legacy name, a broken link or font and invalid colour operators still stop the job
const SOFT = /^(contrast|text palette|overlap)/i;
const QA_KNOB = /design|colou?r|change.?map|fit|auto-config|T2/i;

// ---------- the pipeline for one job
async function runJob(job) {
  const J = job.dir, R = rel(J);
  try {
    const solo = job.meta.scripts_only;   // --scripts-only: no agent call at all (trial of the scripts, 0 tokens)
    // spelling to the document's own variant is a rule, not a judgement (CLAUDE.md 2026-11-27): applied by script, so a
    // missed proofreader call can't leave a K5 failure (2026-12-04 scripts trial: 4 of 6 jobs failed only on this)
    await stage(job, 'spelling', async () => {
      const c = readJ(path.join(J, '01-analysis/grammar-candidates.json'), { candidates: [] }).candidates.filter((x) => ['spelling variant', 'possessive'].includes(x.kind));   // possessive: portal R-6.6 has no other fix (wfa 2026-12-10)
      if (!c.length) return 0;
      const f = path.join(J, '01-analysis/spelling-accept.json'); writeJ(f, { accept: c.map((x) => x.id) });
      const a = await py('tools/plan_apply.py', 'proof', J, f); log(job, `spelling: ${a.out.trim() || a.err.trim()}`);
      return c.length;
    });
    if (!solo) await stage(job, 'proofread', async () => {
      const lines = (await py('-c', `import sys,json;sys.path.insert(0,'tools/inplace');from grammar_scan import lines_of;print('\\n'.join(f"{l} {'[P] ' if p else ''}{t}" for _,l,t,p in lines_of(r'${path.join(J, '00-source/source.pdf')}')))`)).out;
      const cands = read(path.join(J, '01-analysis/grammar-candidates.json'));
      const r = await agent(job, 'proofreader', `Document lines:\n${lines}\n\nGrammar candidates (script):\n${cands}`, { model: 'sonnet', tools: [], turns: 1 });
      const m = r.text.match(/\{[\s\S]*\}/); const f = path.join(J, '01-analysis/proofread-reply.json');
      fs.writeFileSync(f, m ? m[0] : '{}');
      const a = await py('tools/plan_apply.py', 'proof', J, f); log(job, a.out.trim() || a.err.trim());
    });
    await stage(job, 'build-v1', async () => { await buildSh(job, 'v1'); const c = await check(job, 'v1'); job.meta.v1_failing = Object.fromEntries(c.fixable.map((x) => [x.name, parseInt(x.detail, 10) || 1])); save(job); return c.fixable.length; });
    await stage(job, 'advisor', async () => {
      const g = readJ(path.join(J, job.meta.final_pdf.includes('04-') ? '04-assembly/qa/gates.json' : '02-inplace/qa/gates.json'));
      const tri = readJ(path.join(J, '01-analysis/triage.json'));
      // the scripts' plan first (triage-proven fit options, light washes/panels): the advisor reviews it, never starts blank
      const design = JSON.parse((await py('tools/inplace/design.py', 'propose', path.join(J, '02-inplace/v1-text.pdf'))).out.split('\n').filter((l) => l.startsWith('{')).pop() || '{}');   // MuPDF warnings share stdout (omnichannel 2026-12-09)
      const planF = path.join(J, '05-qa/JOB-PLAN.json');
      // a logo-like colour outside the brand family is kept without a question (user 2026-12-08: design decisions do not
      // hold a file back; decisions.md "Palette only": never asked). Kept, it cannot fail the palette gate (whitepaper
      // #EC9B31); if it is not a logo, QA remarks on it and the colour map takes it to a blue
      const flagged = (read(path.join(J, '01-analysis/colour-proposal.md'), '').match(/Flagged colours.*?:\*\*\s*(.*)/)?.[1] || '').match(/#[0-9A-F]{6}/gi) || [];
      if (!(job.meta.reanswer && fs.existsSync(planF))) writeJ(planF, { tiers: Object.fromEntries(tri.pages.map((p) => [String(p.page), p.tier])), fit: job.meta.fit_options || {}, colours: Object.fromEntries(flagged.map((h) => [h.toUpperCase(), 'keep'])), design, answered: {}, builder: [], qa_watch: [], by: 'scripts' });
      // only real decisions call the advisor (FIX-PLAN item 6): tiers, fit options, open questions, the user's notes.
      // Colours are decided by the colour map + rules/decisions.md (flagged ones are client questions), design layers by
      // design.py propose: confirming those cost 160-260k Opus tokens per job and changed nothing (2026-12-04 runs)
      const need = tri.pages.some((p) => p.tier !== 'T0' || p.confidence === 'low') || g.needs_answer || Object.keys(job.meta.fit_options).length
        || fs.existsSync(job.meta.source.path.replace(/\.pdf$/i, '.notes.md')); // the user's notes are design decisions
      let res = 'skipped';
      if (need && !solo && !job.meta.reanswer && !CFG.simple) {
        const before = read(planF);
        const r = await agent(job, 'advisor', 'Review and edit 05-qa/JOB-PLAN.json (pre-filled by the scripts).', { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Bash(python -P -E tools/zoom.py *)'], turns: 14 });
        let ok = true; try { JSON.parse(read(planF)); } catch { ok = false; fs.writeFileSync(planF, before); }
        res = r.ok && ok ? 'plan' : 'scripts plan (advisor failed)';
      } else log(job, 'advisor skipped: no open decisions');
      // the user's answers (<pdf>.answers.json beside the source) win over the advisor's plan
      const ans = answersOf(job.meta.source.path); job.meta.answers_sha = ansSha(job.meta.source.path);
      {   // standing user rules found by the scripts, not the advisor's call (user 2026-12-05: Bajaj grey boxes came back
          // when the advisor emptied drop_shadows): shadows, grid textures, blended photos; answers.json can still override
        const p = readJ(planF); p.design = p.design || {};
        for (const k of ['drop_shadows', 'remove_images', 'remove_logo', 'grid_paths']) p.design[k] = [...new Map([...(p.design[k] || []), ...(design[k] || [])].map((v) => [JSON.stringify(v), v])).values()];
        p.design.remove = [...new Map([...(p.design.remove || []), ...(design.icon_tiles || [])].map((v) => [JSON.stringify(v), v])).values()];   // icon tiles: removed whole
        if (!(p.design.move || []).length && (design.move || []).length) p.design.move = design.move;   // bullets + button on the paragraph edge
        if (design.unblend_photos) p.design.unblend_photos = true;
        writeJ(planF, p);
      }
      // "design is final" notes: no Look (batch 2026-12-08a: it removed the Teams p1 hero photo); standing fixes come from propose
      const designFinal = /design is final/i.test(read(job.meta.source.path.replace(/\.pdf$/i, '.notes.md')) || '');
      if (designFinal) log(job, 'look skipped: design is final');
      if (!solo && !job.meta.reanswer && !designFinal) {   // Look step (SYSTEM-PLAN step 2): doubtful objects are decided by sight, from rendered options
        const L = path.join(J, '05-qa/look'), src = path.join(J, '02-inplace/v1-text.pdf'), oj = path.join(L, 'objects.json'), cj = path.join(L, 'cand/candidates.json'), lj = path.join(L, 'LOOK.json');
        fs.rmSync(L, { recursive: true, force: true }); fs.mkdirSync(L, { recursive: true });
        await py('tools/inplace/design.py', 'objects', src, oj, path.join(L, 'sheets'));
        await py('tools/inplace/design.py', 'candidates', src, oj, path.join(L, 'cand'), '16');   // the 16 largest decisions: every strip is re-read on each later turn of the call
        const cands = readJ(cj, []);
        if (!cands.length) log(job, 'look skipped: no doubtful object');
        else {
          try { await agent(job, 'look', `Folder: ${rel(L)} (${cands.length} decision(s), ${job.meta.pages.length} page(s)). Write ${rel(L)}/LOOK.json.`, { model: 'opus' /* user 2026-12-08: accuracy over tokens; it decides before the first build */, tools: ['Read', 'Write'], turns: 16 }); }
          catch (e) { log(job, `look stopped: ${e.message}`); }
          if (readJ(lj, null)?.decisions) {   // confident decisions -> settings; the rest is listed for the Check step, never guessed
            const p = readJ(planF), tmp = path.join(L, 'design.json'); writeJ(tmp, p.design || {});
            p.design_before_look = p.design || {}; writeJ(path.join(L, 'design.before.json'), readJ(path.join(J, '02-inplace/design.json'), null));
            const r = await py('tools/inplace/design.py', 'decide', oj, cj, lj, tmp);
            const [done, open] = (r.err || '').split(/^open:$/m).map((x) => (x || '').split('\n').map((l) => l.trim()).filter((l) => /^p\d+\.\S+ (remove|blue|recolour|royal|button|ask|keep)/.test(l)));
            if (r.code === 0) {   // a label read from pixels becomes live text: the content check must expect it (an "(image text)" row)
              const cf = path.join(J, 'approved-change-map.md'), md = read(cf).split('\n'); let at = md.findIndex((l) => /^\|---/.test(l)), k = 0;
              while (at >= 0 && (md[at + 1] || '').startsWith('|')) at++;
              for (const [pg, , label] of (readJ(tmp).white_buttons || []).filter((b) => b[2])) {
                const row = `| DL-${++k} | ${pg} | - | (image text) | ${label} | DESIGN | button label was pixels: redrawn as live text, wording read from the page by the Look step | rules/decisions.md 2026-12-08 | Approved |`;
                if (at >= 0 && !md.some((l) => l.includes(`| ${pg} | - | (image text) | ${label} |`))) md.splice(++at, 0, row);
              }
              fs.writeFileSync(cf, md.join('\n'));
            }
            if (r.code === 0) { p.design = readJ(tmp); p.qa_watch = [...(p.qa_watch || []), ...(open || []).map((l) => `Look, undecided: ${l}`)]; writeJ(planF, p); }
            log(job, `look: ${(done || []).length} decision(s) applied${done?.length ? ' (' + done.join('; ').slice(0, 300) + ')' : ''}, ${(open || []).length} left for the Check step`);
          } else log(job, 'look wrote no decisions: the scripts plan stands');
        }
      }
      const withAnswers = () => {
      if (ans.colours || ans.design) {   // design: the user's layout settings (Bajaj 2026-12-04 "align the CTA left": move)
        const p = readJ(planF); p.colours = { ...p.colours, ...(ans.colours || {}) }; p.design = p.design || {};
        // a list is added to the scripts' finds, not instead (a "remove" answer must not drop the scripts' icon tiles)
        for (const [k, v] of Object.entries(ans.design || {})) p.design[k] = Array.isArray(v) && Array.isArray(p.design[k]) ? [...new Map([...p.design[k], ...v].map((x) => [JSON.stringify(x), x])).values()] : v;
        writeJ(planF, p);
      }
      }; withAnswers();
      const a = await py('tools/plan_apply.py', 'plan', J); log(job, a.out.trim() || a.err.trim());
      if (ans.colours || ans.rows) {   // answered: Flagged rows become Approved, their questions (and colour questions) are closed
        const cf = path.join(J, 'approved-change-map.md'); const done = new Map(); const by = `answered by the user ${new Date().toISOString().slice(0, 10)}`;
        const md = read(cf).split('\n').map((l) => {   // F- rows come before the Q- rows that point at them
          const c = l.split('|').map((x) => x.trim());
          // a Protected row the user says is not a quote (kotak 2026-12-04: italic narrative auto-protected) is answered the same way
          // an auto N- row the user overrides (bajaj 2026-12-05: "IZO™ SDWAN" -> "SD-WAN", not the doubled possessive) too
          // a row ID key ("F-002") wins over the original text: same text, different answers (enabling p6/p9 "IZO™+" 2026-12-18)
          const key = ans.rows?.[c[1]] != null ? c[1] : c[4];
          if (/^[FPN]-\d+$/.test(c[1]) && ['Flagged', 'Protected', 'Approved'].includes(c[9]) && ans.rows?.[key] != null) {
            // [fit:shrink]: answered after v1, so the plan never fitted it; full size is tried first
            done.set(c[1], ans.rows[key]); c[5] = ans.rows[key]; c[7] = `${c[7]}; ${by} [fit:shrink]`; c[9] = 'Approved'; return c.join(' | ').trim();
          }
          const hex = c[3]?.match(/^Colour (#[0-9A-F]{6}) /)?.[1];
          const a = done.get(c[2]) ?? ans.colours?.[hex];
          if (/^Q-\d+$/.test(c[1]) && /^OPEN/i.test(c[4] || '') && a != null) { c[4] = `${a} (${by})`; return c.join(' | ').trim(); }
          return l;
        });
        fs.writeFileSync(cf, md.join('\n')); log(job, `answers applied: ${done.size} row(s), colours ${Object.keys(ans.colours || {}).length}`);
      }
      { const sha = job.meta.answers_sha; job.meta = readJ(path.join(J, 'job.json')); job.meta.answers_sha = sha; delete job.meta.reanswer; save(job); }
      return res;
    });
    // a page triage sent to manual (no reliable automatic route) blocks delivery: stop before builder and QA tokens are spent
    const manual = job.meta.pages.filter((p) => p.tier === 'manual').map((p) => p.page);
    if (manual.length) return finish(job, 'needs_manual', `page(s) ${manual.join(', ')} need a manual rebuild (see 01-analysis/triage.md); the in-place pages are in 02-inplace/v1.pdf`);
    if (t2Pages(job).length) await stage(job, 't2', async () => {
      const pages = t2Pages(job).join(',');
      let r = await py('tools/t2.py', J, pages); log(job, r.out.trim().split('\n').pop() || r.err.slice(-200));
      if (!solo) await agent(job, 'patcher', `T2 pages: ${pages}. Rebuild command: python -P -E tools/t2.py ${R} ${pages}. Any added live text must use Trebuchet MS: check-pdf rejects other fonts. Preserve an existing heading image overlay and its single searchable Trebuchet text layer when they already render correctly. Only tools/t2.py and python -c can run here: write the page into auto-config.json yourself (Edit/Write), not through a generator script.`, { model: 'sonnet', tools: ['Read', 'Edit', 'Write', `Bash(python -P -E tools/t2.py *)`, 'Bash(python -P -E -c *)'], turns: 20 });
      if (!fs.existsSync(path.join(J, '03-build/t2.pdf'))) throw Object.assign(new Error('T2 build produced no PDF'), { escalate: true });
      await emptyT2(J, pages);
    });
    // the builder decides, the script builds (2026-12-08: 64 of 77 builder calls ran out of turns or tokens running
    // builds inside the call). It only edits the settings files; one build follows here. Opus, not Sonnet: there is one
    // try, so it must be right (user 2026-12-08: speed and accuracy over tokens); serious design issues -> Opus 4.8
    const build = async (v, task, serious = false, noAgent = false) => {
      if (serious && !noAgent) log(job, `${v}: serious design issues: builder on ${CFG.models.design}`);
      // a build of this version left by an earlier run must not pass for the builder's (batch 07c 2026-12-08 --continue:
      // 4 builders hit max turns and the old v3 from the run before was checked and delivered)
      fs.rmSync(path.join(J, `02-inplace/${v}.pdf`), { force: true });
      const setF = ['02-inplace/colour-map.json', '02-inplace/design.json'].map((x) => path.join(J, x)), was = setF.map((x) => read(x, null));
      if (!noAgent) await agent(job, 'builder', `The coordinator builds ${v} after your reply: edit the settings only.
${task}`, { model: serious ? 'design' : 'opus', tools: ['Read', 'Edit', 'Write', 'Glob', 'Bash(python -P -E tools/inplace/design.py list *)', 'Bash(python -P -E tools/zoom.py *)'], turns: CFG.builderTurns });
      // a settings file the builder left broken would crash the build: the copy from before the call goes back
      setF.forEach((x, i) => { try { if (fs.existsSync(x)) JSON.parse(read(x)); } catch { if (was[i] === null) fs.rmSync(x, { force: true }); else fs.writeFileSync(x, was[i]); log(job, `${v}: ${path.basename(x)} was left invalid by the builder: restored`); } });
      // the user's colour answers win over the builder (evolving 2026-12-07: the v4 builder emptied `keep` and mapped the
      // oranges the user had answered "keep"): put them back and rebuild when it changed them
      const cmF = path.join(J, '02-inplace/colour-map.json'), cm = readJ(cmF, null);
      const answered = answersOf(job.meta.source.path).colours || {};
      if (cm && Object.keys(answered).length) {
        const before = JSON.stringify(cm);
        for (const [h, a] of Object.entries(answered)) {
          const H = h.toUpperCase();
          if (/^keep$/i.test(a)) { cm.keep = [...new Set([...(cm.keep || []), H])]; for (const k of ['text', 'text_dark', 'fill']) if (cm[k]) delete cm[k][H]; }
          else if (/^#[0-9A-F]{6}$/i.test(a)) { cm.fill = { ...(cm.fill || {}), [H]: a.toUpperCase() }; cm.keep = (cm.keep || []).filter((x) => x !== H); }
        else if (/^text:\s*#[0-9A-F]{6}$/i.test(a)) { const t = a.slice(5).trim().toUpperCase(); cm.text = { ...(cm.text || {}), [H]: t }; cm.text_dark = { ...(cm.text_dark || {}), [H]: '#FFFFFF' }; if (cm.fill) delete cm.fill[H]; cm.keep = [...new Set([...(cm.keep || []), H])]; }
        }
        if (JSON.stringify(cm) !== before) { writeJ(cmF, cm); log(job, `${v}: user colour answers restored in colour-map.json (the builder changed them); rebuilt`); await sh('bash', ['tools/inplace/run.sh', job.slug, v], { ok: [0, 1] }); }   // exit 1 = a check failed: check() reads it
      }
      if (!fs.existsSync(path.join(J, `02-inplace/${v}.pdf`))) await buildSh(job, v); // the builder must not skip the build
      return check(job, v);
    };
    let g = await stage(job, 'build-v2', async () => { await buildSh(job, 'v2'); return (await check(job, 'v2')).fixable.length; });
    {   // a gate that passed in v1 and fails now was broken by the Look step's settings: take them back and rebuild (0 tokens),
        // before any agent is asked to repair what no setting of its own caused (InterGlobe 2026-12-08: 298k builder tokens)
      const planF = path.join(J, '05-qa/JOB-PLAN.json'), p = readJ(planF, {}), now = g ? (await check(job, 'v2')).fixable : [];
      // new, or clearly worse than in v1 (NBFC 2026-12-08: contrast 2 -> 52 spans after a Look recolour)
      const fresh = now.filter((x) => (parseInt(x.detail, 10) || 1) > 1.5 * ((job.meta.v1_failing || {})[x.name] || 0)).map((x) => x.name);
      if (fresh.length && p.design_before_look) {
        log(job, `look undone: its settings broke ${fresh.join(', ')} (passed in v1)`);
        p.design = p.design_before_look; delete p.design_before_look; p.qa_watch = [...(p.qa_watch || []), `Look decisions were taken back (they broke: ${fresh.join(', ')})`]; writeJ(planF, p);
        const ans = answersOf(job.meta.source.path);
        if (ans.design) { for (const [k, v] of Object.entries(ans.design)) p.design[k] = Array.isArray(v) && Array.isArray(p.design[k]) ? [...new Map([...p.design[k], ...v].map((x) => [JSON.stringify(x), x])).values()] : v; writeJ(planF, p); }
        const df = path.join(J, '02-inplace/design.json'), was = readJ(path.join(J, '05-qa/look/design.before.json'), null);
        if (was) writeJ(df, was); else fs.rmSync(df, { force: true });
        const cf = path.join(J, 'approved-change-map.md'); fs.writeFileSync(cf, read(cf).split('\n').filter((l) => !/^\| DL-\d+ \|/.test(l)).join('\n'));
        await py('tools/plan_apply.py', 'plan', J); await buildSh(job, 'v2'); g = (await check(job, 'v2')).fixable.length;
      }
    }
    if (solo) { const s = await check(job, 'v2'); return finish(job, 'scripts-only', g ? `scripts leave ${g} failing gate(s): ${failText(s).slice(0, 600)}` : s.needs_answer ? 'script gates pass except open client questions (agents not run)' : 'all script gates pass (agents not run)'); }
    // "no knob, no agent" (FIX-PLAN item 5): the builder only changes settings files, so it is called only for failures
    // a settings file can fix; anything else (a script bug, a missing link, a font) goes straight to the open items
    const noKnob = (gg) => gg.fixable.filter((x) => !KNOB.test(x.name));
    // content fails only with EXTRA words that no Approved row proposes: nothing in the change map or the fit options put
    // them there, so no setting takes them out (a script added text); the builder is not called
    const strayWords = () => {
      const errs = read(path.join(J, '02-inplace/qa/content-compare.md')).split('\n').filter((l) => /^\| ERROR \|/.test(l)).map((l) => l.split('|').map((x) => x.trim()));
      if (!errs.length || !errs.every((c) => /^EXTRA words/.test(c[2]))) return '';
      const rows = read(path.join(J, 'approved-change-map.md')).split('\n').map((l) => l.split('|').map((x) => x.trim())).filter((c) => /^[A-Z]+-\d/.test(c[1] || '') && /approved/i.test(c[9] || ''));
      const stray = errs.filter((c) => !c[4].split(/,\s*/).some((w) => rows.some((r) => r[2] === c[3] && (r[5] || '').includes(w))));
      return stray.length === errs.length ? stray.map((c) => `p${c[3]}: ${c[4]}`).join('; ') : '';
    };
    if (g > 0) {
      const bad = noKnob(await check(job, job.meta.version));
      const stray = (await check(job, job.meta.version)).fixable.some((x) => /^content/i.test(x.name)) ? strayWords() : '';
      if (stray) return finish(job, 'escalated', `words on the page that no approved row adds (${stray.slice(0, 300)}): a script put them there, no setting removes them (a tool bug: fix the script, then rerun)`);
      if (bad.length) return finish(job, 'escalated', `no settings fix exists for: ${failText({ fixable: bad }).slice(0, 600)} (a tool bug: fix the script, then rerun)`);
    }
    // loop until it passes (user 2026-12-04: no fixed number of repair rounds; quality, time and tokens are what count).
    // A round that fixes nothing stops the job with its blocker (often a wrong check: for us to fix, not the builder);
    // the token cap and time budget in agent() are the hard stops.
    const nextV = () => `v${parseInt(String(job.meta.version).slice(1), 10) + 1}`;
    // a leftover contrast / text-palette / overlap gate is a remark in the simple flow: QA sees it and can fix it in the
    // settings; no builder round for it (ccaas-survey 2026-12-09: three Opus builder calls ran out of turns on contrast)
    if (CFG.simple && g > 0 && (await check(job, job.meta.version)).fixable.every((x) => SOFT.test(x.name))) { log(job, 'only remark gates fail: no builder round, QA next'); g = 0; }
    while (g > 0) {
      const v = nextV();
      const g2 = await check(job, job.meta.version);
      // serious = a design gate (contrast worse than the source, palette, link areas, overlap) still fails
      const serious = g2.fixable.some((x) => /contrast|palette|link areas|overlap/i.test(x.name));
      const n = await stage(job, `build-${v}`, async () => {
        job.meta.repairs.gate++; save(job);
        return (await build(v, `The plan (05-qa/JOB-PLAN.json) is already applied. Fix these failing gates:\n${failText(g2)}`, serious)).fixable.length;
      });
      if (CFG.simple && n > 0 && (await check(job, job.meta.version)).fixable.every((x) => SOFT.test(x.name))) break;   // delivered with the remark
      if (n >= g || (CFG.simple && n > 0)) return finish(job, 'escalated', `gates: round ${v} fixed nothing (${n} left): ${failText(await check(job, job.meta.version)).slice(0, 600)}`);
      g = n;
    }
    const ok = await stage(job, 'qa', async () => {
      if (!takeQcRun(job, 'qa')) return 'limit';
      fs.rmSync(path.join(J, '05-qa/QA-FINDINGS.json'), { force: true });
      // QA fixes what it finds (user 2026-12-09): it saw the page, so it edits the two settings files itself; a second
      // agent that never saw the page no longer turns its prose into settings. A file it leaves invalid goes back
      const setQ = ['02-inplace/colour-map.json', '02-inplace/design.json'].map((x) => path.join(J, x)), wasQ = setQ.map((x) => read(x, null));
      // complete = valid JSON with a findings list and a design result per page; a dead or cut-off call is retried once
      // (6 jobs ended "QA wrote no findings file" with 0 tokens, 2026-12-04..07)
      const complete = () => { try { const q = JSON.parse(read(path.join(J, '05-qa/QA-FINDINGS.json'))); return Array.isArray(q.findings) && new Set((q.design_qa || []).map((d) => Number(d.page))).size >= job.meta.pages.length; } catch { return false; } };
      for (let i = 0; i < 2 && !complete(); i++) {
        if (i) log(job, 'QA left no complete findings file: one retry');
        await agent(job, 'qa', `Output PDF: ${job.meta.final_pdf}. Sheets: ${rel(path.dirname(path.join(ROOT, job.meta.final_pdf)))}/qa/sheet-pNN.png (for T0 jobs 02-inplace/qa). The document has ${job.meta.pages.length} page(s): "design_qa" needs one entry for each.`, { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Glob', 'Bash(python -P -E tools/zoom.py *)', 'Bash(python -P -E tools/inplace/design.py list *)'], turns: 30 });
      }
      let valid = true;
      setQ.forEach((x, i) => { try { if (fs.existsSync(x)) JSON.parse(read(x)); } catch { valid = false; } });
      if (!valid) { setQ.forEach((x, i) => (wasQ[i] === null ? fs.rmSync(x, { force: true }) : fs.writeFileSync(x, wasQ[i]))); log(job, 'QA left a settings file invalid: both restored, the builder fixes the findings'); }
      job.meta.qa_fixed = valid && setQ.some((x, i) => read(x, null) !== wasQ[i]); save(job);
      return complete() ? 'done' : 'no findings file';
    });
    if (ok === 'limit') return finish(job, 'escalated', `QC run limit (${CFG.qcLimit}) reached before QA`);
    if (ok !== 'done') return finish(job, 'escalated', 'QA left no complete findings file in 2 calls (see logs/qa.log)');
    const openMajor = () => (readJ(path.join(J, '05-qa/QA-FINDINGS.json'), { findings: [] }).findings || []).filter((f) => f.status === 'open' && ['critical', 'major'].includes(f.severity) && !/user/i.test(f.fix_via || ''));
    const fixable = () => openMajor().filter((f) => QA_KNOB.test(f.fix_via || ''));
    // QA findings no in-place setting can fix (feathered photo edges, a grid baked into a flattened picture): only those
    // pages are rebuilt in HTML (T2), merged over the in-place file and rechecked (user 2026-12-05: "content and colours
    // in the PDF, visuals rebuilt in HTML, merged"). Once per job, at most a third of the pages (min 2): more than that
    // is a redesign, which the user orders with --redesign.
    const noKnobQa = () => openMajor().filter((f) => !QA_KNOB.test(f.fix_via || ''));
    const stuckText = (l) => l.map((f) => `${f.id} p${f.page} ${f.what} (fix via ${f.fix_via})`).join('; ').slice(0, 600);
    let stuck = noKnobQa();
    if (stuck.length && !CFG.simple) {
      const pages = [...new Set(stuck.map((f) => Number(f.page)).filter((p) => job.meta.pages.some((q) => q.page === p)))];
      const max = Math.max(2, Math.ceil(job.meta.pages.length / 3));
      // the HTML page rebuild is off the automatic path (user 2026-12-07, SYSTEM-PLAN: back only if pilots show pages the
      // in-place operations cannot fix). It made things worse where it ran: Cavell p1 came out almost blank, Banca p10 81 % off
      if (!CFG.htmlRebuild) return finish(job, 'escalated', `QA findings no setting can fix: ${stuckText(stuck)}`);
      if (!pages.length || pages.length > max) return finish(job, 'escalated', `QA findings with no settings fix on ${pages.length || 'unknown'} page(s) (HTML rebuild limit ${max}): ${stuckText(stuck)}`);
      const rc = await stage(job, 'rebuild-stuck', async () => {
        for (const p of job.meta.pages) if (pages.includes(p.page) && p.tier !== 'T2') { p.tier = 'T2'; p.reasons = [...(p.reasons || []), 'QA finding with no in-place fix: rebuilt in HTML']; }
        save(job); log(job, `QA findings with no settings fix: page(s) ${pages.join(', ')} rebuilt in HTML and merged`);
        const all = t2Pages(job).join(',');
        const r = await py('tools/t2.py', J, all); log(job, r.out.trim().split('\n').pop() || r.err.slice(-200));
        const list = stuck.map((f) => `- ${f.id} p${f.page} [${f.severity}] ${f.what} (where: ${f.where})`).join('\n');
        await agent(job, 'patcher', `T2 pages: ${all}. Rebuild command: python -P -E tools/t2.py ${R} ${all}\nPage(s) ${pages.join(', ')} are rebuilt because QA found problems no in-place setting can fix. The rebuild must clear them:\n${list}\nOnly tools/t2.py and python -c can run here: write the page into auto-config.json yourself (Edit/Write), not through a generator script.`,
          { model: 'sonnet', tools: ['Read', 'Edit', 'Write', `Bash(python -P -E tools/t2.py *)`, 'Bash(python -P -E -c *)'], turns: 20 });
        if (!fs.existsSync(path.join(J, '03-build/t2.pdf'))) throw Object.assign(new Error('HTML rebuild produced no PDF'), { escalate: true });
        await emptyT2(J, all);
        job.meta.stages.t2 = { done: true, seconds: 0, result: null }; save(job);   // from here the final file is the merged one
        await check(job, job.meta.version);
        if (!takeQcRun(job, 'recheck')) return 'limit';
        await agent(job, 'recheck', `Output PDF: ${job.meta.final_pdf}. Page(s) ${pages.join(', ')} were rebuilt in HTML to clear: ${stuck.map((f) => f.id).join(', ')}. Check those findings and that nothing on those pages was lost against the source.`,
          { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Glob', 'Bash(python -P -E tools/zoom.py *)'], turns: 20 });
        return 'done';
      });
      if (rc === 'limit') return finish(job, 'escalated', `QC run limit (${CFG.qcLimit}) reached before the recheck of the rebuilt page(s)`);
      stuck = noKnobQa();
      if (stuck.length) return finish(job, 'escalated', `still open after rebuilding page(s) ${pages.join(', ')} in HTML: ${stuckText(stuck)}`);
    }
    // QA loop: fix every open critical/major finding -> gates -> recheck, until none is left or a round fixes nothing
    for (let open = fixable().length, r = 1; open > 0; r++) {
      const v = nextV(), before = job.meta.version;
      await stage(job, `repair-qa-${r}`, async () => {
        job.meta.repairs.qa = r; save(job);
        // findings QA already fixed in the settings need no builder: the script builds. The builder gets only the rest
        const todo = fixable().filter((f) => !(job.meta.qa_fixed && f.fixed_in_settings));
        if (!todo.length) { log(job, `${v}: QA fixed its ${fixable().length} finding(s) in the settings: script build, no builder`); await build(v, '', false, true); return; }
        const list = todo.map((f) => `- ${f.id} p${f.page} [${f.severity}] ${f.what} (where: ${f.where}; fix via ${f.fix_via})`).join('\n') + (job.meta.qa_fixed ? '\nQA already edited the settings for its other findings: keep those edits.' : '');
        // serious = an open critical/major QA finding fixed through design settings (not wording or the user)
        await build(v, `REPAIR (QA findings). Fix ALL of these through the settings, then make sure the gates still pass:\n${list}`, fixable().some((f) => /design|colour|T2/i.test(f.fix_via || '')));
      });
      // nobody looks again after the repair build, so a script compares it with the build before: a page that changed
      // over 35 % of its picture is a fix gone wrong (ccaas-survey 2026-12-09: tile fills painted whole pages Royal), and
      // the build before is delivered instead, with the findings as remarks
      if (job.meta.version !== before && fs.existsSync(path.join(J, `02-inplace/${before}.pdf`))) {
        const dj = path.join(J, 'logs/repair-diff.json');
        await py('tools/pagediff.py', path.join(J, `02-inplace/${before}.pdf`), path.join(J, `02-inplace/${job.meta.version}.pdf`), dj);
        // a page that moved back towards the source is a fix (hosted-calling 2026-12-10: QA undid a Look wash that painted p3 Azure)
        const src = path.join(J, '00-source/source.pdf'), toSrc = async (v) => { const o = path.join(J, `logs/src-diff-${v}.json`); await py('tools/pagediff.py', src, path.join(J, `02-inplace/${v}.pdf`), o); const m = Object.fromEntries((readJ(o, { pages: [] }).pages || []).map((p) => [p.page, p.changed])); fs.rmSync(o, { force: true }); return m; };
        const [sb, sn] = [await toSrc(before), await toSrc(job.meta.version)];
        const wild = (readJ(dj, { pages: [] }).pages || []).filter((p) => p.changed > 35 && !(sn[p.page] < sb[p.page]));
        if (wild.length) { log(job, `${job.meta.version}: the repair changed page(s) ${wild.map((p) => `${p.page} (${p.changed}%)`).join(', ')} too much: ${before} is kept`); job.meta.repair_rolled_back = wild.map((p) => p.page); await check(job, before); }
      }
      if (CFG.simple) break;   // one repair build; what it left is listed for the user, not chased
      const rc = await stage(job, `recheck-${r}`, async () => {
        if (!takeQcRun(job, 'recheck')) return 'limit';
        await agent(job, 'recheck', `Output PDF: ${job.meta.final_pdf}. Changed in the repair: see 02-inplace/BUILD-NOTES.md.`, { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Glob', 'Bash(python -P -E tools/zoom.py *)'], turns: 20 });
        return 'done';
      });
      if (rc === 'limit') return finish(job, 'escalated', `QC run limit (${CFG.qcLimit}) reached before recheck ${r}`);
      const now = fixable().length;
      if (now >= open) return finish(job, 'escalated', `QA round ${r} fixed nothing: ${fixable().map((f) => `${f.id} p${f.page} ${f.what}`).join('; ').slice(0, 600)}`);
      open = now;
    }
    const final = await check(job, job.meta.version);
    const open = openMajor();
    // findings QA routes to the user (fix_via names the user) are not counted in openMajor: name them, or the reason reads
    // "0 open QA findings" while visual QA fails (jenkins 2026-12-04, cover texture)
    const forUser = (readJ(path.join(J, '05-qa/QA-FINDINGS.json'), { findings: [] }).findings || [])
      .filter((f) => f.status === 'open' && ['critical', 'major'].includes(f.severity) && /user/i.test(f.fix_via || ''));
    if (CFG.simple) {
      const hard = final.fixable.filter((x) => !SOFT.test(x.name)), soft = final.fixable.filter((x) => SOFT.test(x.name));
      if (hard.length) return finish(job, 'escalated', `gates still failing: ${failText({ fixable: hard }).slice(0, 600)}`);
      if (final.needs_answer) return finish(job, 'needs_answer', 'ready except open client questions (delivery blocked until answered)');
      // a finding QA fixed in the settings and the kept repair build applied is not listed as open: it was written about the
      // build before (ccaas-survey 2026-12-09: 9 "wave tile" remarks, all solid in the delivered v3)
      const applied = (f) => job.meta.repairs.qa && !job.meta.repair_rolled_back && job.meta.qa_fixed && f.fixed_in_settings;
      const major = [...openMajor(), ...forUser], done = major.filter(applied);
      // a legacy logo left on the page is a legacy name left in: it stops the file (user 2026-12-09, video playbook p1-p3
      // Kaleyra logos were delivered as "design remarks")
      const logoLeft = major.filter((f) => !applied(f) && /logo/i.test(f.what || '') && /kaleyra|izo|vayu|globalrapide|legacy/i.test(f.what || ''));
      if (logoLeft.length) return finish(job, 'escalated', `legacy logo left: ${logoLeft.map((f) => `${f.id} p${f.page} ${String(f.what || '').slice(0, 160)}`).join('; ').slice(0, 600)}`);
      const left = [...soft.map((x) => `gate ${x.name}: ${String(x.detail).slice(0, 140)}`), ...major.filter((f) => !applied(f)).map((f) => `${f.id} p${f.page} ${String(f.what || '').slice(0, 140)}`)];
      const note = [left.length ? `${left.length} design remark(s) to look at${job.meta.repair_rolled_back ? ` (the repair build broke page(s) ${job.meta.repair_rolled_back.join(', ')}: the build before it is delivered)` : ''}: ${left.join('; ').slice(0, 900)}` : '',
        done.length ? `${done.length} QA finding(s) fixed by the repair build, not rechecked: ${done.map((f) => `${f.id} p${f.page}`).join(', ')}` : ''];
      return finish(job, 'delivered', note.filter(Boolean).join('. '));
    }
    if (!final.fixable.length && !open.length && forUser.length) return finish(job, 'needs_answer', `ready except ${forUser.length} design decision(s) for you: ${forUser.map((f) => `${f.id} p${f.page} ${String(f.what || '').slice(0, 300)} (QA suggests: ${String(f.fix_via || '').slice(0, 300)})`).join('; ')}`);
    if (final.fixable.length || open.length || final.visual.status !== 'pass') return finish(job, 'escalated', `after the QA loop: ${final.fixable.length} gate failures, ${open.length} open QA findings`
      + (forUser.length ? `, ${forUser.length} for the user to decide: ${forUser.map((f) => `${f.id} p${f.page} ${String(f.what || '').slice(0, 160)}`).join('; ')}` : ''));
    if (final.needs_answer) return finish(job, 'needs_answer', 'ready except open client questions (delivery blocked until answered)');
    return finish(job, 'delivered');
  } catch (e) {
    if (e.pause) {   // not a result: nothing delivered, nothing tidied, the step is not marked done; the same command resumes it
      job.meta.state = 'paused'; job.meta.reason = `${e.message} (run the same command again after the limit resets: the job resumes at this step)`; save(job);
      log(job, `PAUSED: ${job.meta.reason}`); return job;
    }
    return finish(job, e.escalate ? 'escalated' : 'failed', e.message);
  }
}

function finish(job, state, why = '') {
  job.meta.state = state; job.meta.reason = why; job.meta.finished = new Date().toISOString();
  job.meta.seconds_total = Math.round((Date.parse(job.meta.finished) - Date.parse(job.meta.started || job.meta.created)) / 1000);
  const drift = tidy(job);
  if (drift.length) { log(job, `job folder layout: unexpected ${drift.join(', ')}`); job.meta.layout_drift = drift; }
  if (state !== 'scripts-only' && !job.meta.scripts_only && job.meta.final_pdf && fs.existsSync(path.join(ROOT, job.meta.final_pdf))) deliver(job, state, why);
  save(job); log(job, `FINISHED ${state}${why ? `: ${why}` : ''}`);
  return job;
}

// the one output place (FIX-PLAN items 9 and 11): output/<slug>/ holds the final file and its notes, written only here.
// delivered -> "<name>.pdf"; waiting for client answers or stopped -> "<name> - WAITING FOR ANSWERS.pdf" /
// "<name> - NOT FINAL.pdf" plus OPEN-ITEMS.md (the safety net: never a final file, never nothing)
const WROTE = path.join(JOBS, '.delivered.json');   // what deliver() wrote, per job: file name -> md5 (outside the job folder: survives --fresh)
const md5 = (f) => crypto.createHash('md5').update(fs.readFileSync(f)).digest('hex');
// the user files output folders into sub-folders (output/Cloud/<slug>, 2026-12-07): a job's output stays where its folder is
function outDir(slug) {
  const flat = path.join(OUT, slug); if (fs.existsSync(flat) || !fs.existsSync(OUT)) return flat;
  // one or two folders down (output/Cloud/<slug>, output/archive/Cloud/<slug>: user 2026-12-08 archived older jobs)
  const subs = (d) => fs.readdirSync(d, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => path.join(d, e.name));
  const one = subs(OUT);
  return [...one, ...one.flatMap(subs)].map((d) => path.join(d, slug)).find((q) => fs.existsSync(q)) || flat;
}
// the file a build is measured against: tests/targets.json {slug: path} if listed, else the newest PDF in the job's output folder
function target(slug) {
  const t = readJ(path.join(ROOT, 'tests/targets.json'), {})[slug]; if (t) return path.resolve(ROOT, t);
  const d = outDir(slug); if (!fs.existsSync(d)) return null;
  return fs.readdirSync(d).filter((f) => /\.pdf$/i.test(f) && !/\(system v\d+(-\d+)?\)\.pdf$/.test(f)).map((f) => path.join(d, f)).sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs)[0] || null;
}
// the change log is written from what the build used: change-map rows, colour map, QA findings (nothing filled the template, 2026-12-09)
function changeLog(job, name, findings) {
  const rows = read(path.join(job.dir, 'approved-change-map.md'), '').split('\n').filter((l) => /^\| [A-Z]+-\d+[a-z]? \|/.test(l)).map((l) => l.split('|').slice(1, -1).map((c) => c.trim()));
  const ok = rows.filter((r) => r.at(-1) === 'Approved'), tbl = (rs) => rs.length ? ['| Row | Page | Before | After | Why |', '|---|---|---|---|---|', ...rs.map((r) => `| ${r[0]} | ${r[1]} | ${r[3]} | ${r[4]} | ${r[6]} |`)] : ['none'];
  const cm = readJ(path.join(job.dir, '02-inplace/colour-map.json'), {}), cols = ['text', 'fill', 'stroke'].flatMap((k) => Object.entries(cm[k] || {}).filter(([a, b]) => a.toUpperCase() !== String(b).toUpperCase()).map(([a, b]) => `| ${k} | ${a} | ${b} |`));
  const open = rows.filter((r) => r.at(-1) === 'Flagged' || /^Q-/.test(r[0]) && /OPEN/.test(r.join(' ')));
  return [`# CHANGE-LOG: ${name}`, '', `Build ${job.meta.version}. Only the rows below differ from the source.`, '',
    '## 1. Product-name changes', ...tbl(ok.filter((r) => r[5] === 'PRODUCT-NAME')), '',
    '## 2. Text fixes (typos, grammar, spelling)', ...tbl(ok.filter((r) => r[5] !== 'PRODUCT-NAME')), '',
    '## 3. Colours (source → palette)', ...(cols.length ? ['| Where | Source | Now |', '|---|---|---|', ...cols] : ['none']), '',
    '## 4. Flagged / open questions', ...(open.length ? open.map((r) => `| ${r.join(' | ')} |`) : ['none']), '',
    '## 5. Design remarks (QA)', ...(findings.length ? findings.map((f) => `- ${f.id} p${f.page} [${f.severity}, ${f.status}] ${f.what}`) : ['none']), ''].join('\n');
}
function deliver(job, state, why) {
  // emptied, not removed: Windows refuses to delete a folder open in Explorer (Bajaj 2026-12-04, EPERM)
  const d = outDir(job.slug); fs.mkdirSync(d, { recursive: true });
  // only files this pipeline wrote, and nobody changed since, are replaced. Any other file is the user's (edited in
  // Acrobat or by another tool, user 2026-12-07) and stays; a new build with the same name is written beside it.
  const all = readJ(WROTE, {}), mine = all[job.slug] || {}, kept = [];
  for (const f of fs.readdirSync(d)) { const q = path.join(d, f); if (!fs.statSync(q).isFile()) continue; if (mine[f] === md5(q) || (/^(CHANGE-LOG|QA|OPEN-ITEMS)\.md$/.test(f))) fs.rmSync(q, { force: true }); else kept.push(f); }
  const name = (read(path.join(job.dir, '00-source/ORIGINAL-NAME.txt'), `${job.slug}.pdf`).trim()).replace(/\.pdf$/i, '');
  const tag = state === 'delivered' ? '' : state === 'needs_answer' ? ' - WAITING FOR ANSWERS' : ' - NOT FINAL';
  let file = `${name}${tag}.pdf`;
  for (let n = 0; fs.existsSync(path.join(d, file)); n++) file = `${name}${tag} (system ${job.meta.version}${n ? `-${n}` : ''}).pdf`;
  fs.copyFileSync(path.join(ROOT, job.meta.final_pdf), path.join(d, file));
  if (kept.length) log(job, `output: kept ${kept.length} file(s) the pipeline did not write (${kept.slice(0, 3).join(', ')}); new build: ${file}`);
  const qa = path.join(path.dirname(path.join(ROOT, job.meta.final_pdf)), 'qa');
  const findings = readJ(path.join(job.dir, '05-qa/QA-FINDINGS.json'), { findings: [] }).findings || [];
  const minor = findings.filter((f) => f.status === 'open' && !['critical', 'major'].includes(f.severity));
  const log_ = changeLog(job, name, findings); fs.writeFileSync(path.join(job.dir, 'CHANGE-LOG.md'), log_); fs.writeFileSync(path.join(d, 'CHANGE-LOG.md'), log_);
  fs.writeFileSync(path.join(d, 'QA.md'), [read(path.join(qa, 'GATES.md'), ''), '', '## Visual QA (Opus)',
    ...(findings.length ? findings.map((f) => `- ${f.id} p${f.page} [${f.severity}, ${f.status}] ${f.what}`) : ['not run']),
    ...(minor.length ? ['', `${minor.length} minor note(s) left as they are (do not block delivery).`] : [])].join('\n') + '\n');
  if (state !== 'delivered') {
    const qs = read(path.join(job.dir, 'approved-change-map.md'), '').split('\n').filter((l) => /^\| Q-\d+ .*\| OPEN/.test(l));
    fs.writeFileSync(path.join(d, 'OPEN-ITEMS.md'), [`# ${name}: ${state === 'needs_answer' ? 'waiting for your answers' : 'NOT FINAL, do not send'}`, '',
      `Why: ${why || state}`, '', '## Client questions', ...(qs.length ? qs : ['none']), '',
      '## Open QA findings (critical / major)', ...(findings.filter((f) => f.status === 'open' && ['critical', 'major'].includes(f.severity)).map((f) => `- ${f.id} p${f.page} [${f.severity}] ${f.what} (fix via ${f.fix_via})`)), '',
      'Client questions: see QUESTIONS.md in the batch folder; answer in `answers.json` there (all PDFs) or `<pdf>.answers.json` (this PDF). Design decisions: write your choice in `<pdf>.notes.md` beside the source PDF. Then run the same command again: the job continues from its build.'].join('\n') + '\n');
  }
  all[job.slug] = Object.fromEntries(fs.readdirSync(d).filter((f) => f === file || /^(CHANGE-LOG|QA|OPEN-ITEMS)\.md$/.test(f)).map((f) => [f, md5(path.join(d, f))]));
  writeJ(WROTE, all);
  log(job, `output: ${rel(d)}`);
}

// folder discipline (FIX-PLAN item 10): one layout; step files of earlier builds and empty folders go at the end
const LAYOUT = new Set(['00-source', '01-analysis', '02-inplace', '02-build', '03-build', '04-assembly', '05-qa', 'logs', 'approved-change-map.md', 'CHANGE-LOG.md', 'job.json']);
function tidy(job) {
  const I = path.join(job.dir, '02-inplace'), keep = job.meta.version;
  if (fs.existsSync(I)) for (const f of fs.readdirSync(I)) {
    const m = f.match(/^(v\d+)(-[a-z]+)?\.pdf$/);
    // keep only the final vN.pdf; a file another process still holds (globalrapide 2026-12-10: EPERM on v2-text.pdf
    // killed the coordinator and every job in its pool) stays, the job still ends
    if (m && (m[2] || m[1] !== keep)) try { fs.rmSync(path.join(I, f), { force: true }); } catch (e) { log(job, `tidy: ${f} not removed (${e.code})`); }
  }
  const prune = (p) => { if (!fs.statSync(p).isDirectory()) return; for (const f of fs.readdirSync(p)) prune(path.join(p, f)); if (p !== job.dir && !fs.readdirSync(p).length) fs.rmdirSync(p); };
  prune(job.dir);
  return fs.readdirSync(job.dir).filter((f) => !LAYOUT.has(f));
}

// ---------- batch: rule-based lanes (FINAL-PLAN §5), no model call
async function pool(items, n, fn) { const q = [...items]; await Promise.all(Array.from({ length: Math.min(n, q.length) }, async () => { while (q.length) await fn(q.shift()); })); }

// ---------- stop / resume: a stopped run leaves state "stopped" with the stage it was in; rerunning the same command resumes there
const alive = (pid) => { if (!pid) return false; try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };
function markStopped(m, why) {
  m.state = 'stopped'; m.stopped = new Date().toISOString();
  m.reason = `${why} during "${m.current_stage || 'start'}" (not finished; resume: node tools/job.mjs run ${m.source?.path ? `"${m.source.path}"` : '<pdf>'})`;
}
let running = [];
for (const sig of ['SIGINT', 'SIGTERM', 'SIGBREAK', 'SIGHUP']) process.on(sig, () => {
  for (const j of running) if (j.meta.state === 'running') { markStopped(j.meta, `stopped (${sig})`); save(j); log(j, j.meta.reason); }
  process.exit(130);
});

function status() {
  const rows = fs.readdirSync(JOBS).filter((s) => !/^(regress|look)-/.test(s) && fs.existsSync(path.join(JOBS, s, 'job.json'))).map((s) => readJ(path.join(JOBS, s, 'job.json')));
  for (const m of rows) if (m.state === 'running' && !alive(m.pid)) {
    markStopped(m, 'coordinator process ended'); writeJ(path.join(JOBS, m.slug, 'job.json'), m);
  }
  const md = ['# Jobs', '', `QC runs used: ${readJ(QCF, { count: 0 }).count ?? 0} / ${CFG.qcLimit}`, '', '| job | state | version | portal | internal | visual | tokens | calls | time | reason |', '|---|---|---|---|---|---|---|---|---|---|'];
  for (const m of rows) md.push(`| ${m.slug} | ${m.state} | ${m.version ?? ''} | ${m.outcomes?.portal ?? ''} | ${m.outcomes?.internal ?? ''} | ${m.outcomes?.visual ?? ''} | ${((m.tokens_total || 0) / 1e6).toFixed(2)}M | ${m.calls.length} | ${m.seconds_total ?? ''}s | ${m.reason ?? ''} |`);
  const qs = rows.flatMap((m) => (read(path.join(JOBS, m.slug, 'approved-change-map.md'), '').split('\n').filter((l) => /^\| Q-\d+ .*\| OPEN/.test(l)).map((l) => `- ${m.slug}: ${l}`)));
  md.push('', '## Open client questions (all jobs, asked once)', ...(qs.length ? qs : ['none']));
  fs.writeFileSync(path.join(JOBS, 'STATUS.md'), md.join('\n') + '\n'); console.log(md.join('\n'));
}

// ---------- light redesign (user 2026-12-17): the PDF's content put into the fixed light template (tools/light/).
// Never switched on by the pipeline: `node tools/job.mjs light <pdf...>` first ASKS (user: "before activation of this
// light redesign always ask the user for clarification"): it writes <pdf>.light.json beside the PDF with the questions
// and builds nothing. Only "go": true in that file, for that same source file, starts the build; a changed source asks again.
// Build: extract (scripts) -> light-designer (Opus: content.json, renders itself) -> render + word check + qa.py + gates
// (scripts) -> output/<slug>/<name> - light.pdf beside the files there (job folder jobs/light-<slug>/).
const LIGHT_HELP = {
  go: 'true = rebuild this PDF as a light-background design in the fixed Tata template; false = leave it as it is',
  pages: '"all", or the page numbers to rebuild, e.g. [1, 3]; the other pages stay exactly as the source',
  illustrations: '"frame" = illustrations and photos kept in rounded frames; "omit" = decorative illustrations left out (photos, charts and logos always stay)',
  qr_style: '"dark-on-white" = QR code redrawn dark on a white tile (scans best); "as-source" = the source QR picture as it is',
  footer: 'REQUIRED, the footer is never changed without your answer (user 2026-12-17): "strip" = the source\'s footer kept as a strip across the page bottom (solid Royal band: info line, contact button, social icons, legal text); "line" = a thin rule with the legal text and the social icons, the info line moves into a contact panel',
  notes: 'anything else the designer should know: what to emphasise, layout wishes, pages to treat differently',
};
async function lightBrief(pdf) {
  const f = pdf.replace(/\.pdf$/i, '.light.json'), sha = crypto.createHash('sha256').update(fs.readFileSync(pdf)).digest('hex');
  const b = readJ(f, null);
  if (b && b._source_sha === sha && (b.go === false || (b.go === true && ['strip', 'line'].includes(b.footer)))) return b;
  const found = JSON.parse((await py('tools/light/extract.py', 'scan', pdf)).out.trim() || '{}');
  // the user's answers survive a new scan; a changed source file is asked again (go back to null)
  const keep = b && b._source_sha === sha ? b : {};
  writeJ(f, { _question: `Rebuild "${path.basename(pdf)}" as a light-background design? Fill in the answers below, then run: node tools/job.mjs light "${rel(pdf)}"`,
    _found: { ...found, note: b && b._source_sha !== sha ? 'the source PDF changed since your last answer: please answer again' : undefined },
    _help: LIGHT_HELP, _source_sha: sha, go: null, pages: keep.pages ?? 'all', illustrations: keep.illustrations ?? 'frame', qr_style: keep.qr_style ?? 'dark-on-white', footer: keep.footer ?? null, notes: keep.notes ?? '' });
  return null;
}
async function lightJob(pdf, brief, opts) {
  const sha = crypto.createHash('sha256').update(fs.readFileSync(pdf)).digest('hex');
  const base = path.basename(pdf, '.pdf').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);   // the pipeline's slug: output folder
  let slug = `light-${base.slice(0, 54)}`; const old = readJ(path.join(JOBS, slug, 'job.json'));
  if (old?.source && old.source.sha256 !== sha && path.resolve(old.source.path).toLowerCase() !== path.resolve(pdf).toLowerCase()) slug = `${slug.slice(0, 51)}-${sha.slice(0, 8)}`;
  const dir = path.join(JOBS, slug), m0 = readJ(path.join(dir, 'job.json'));
  // --continue: the designer's content.json is kept and only the scripts run again (after a script fix or a hand fix of
  // content.json): no designer call. Otherwise a light job always starts clean.
  const cont = opts.cont && m0 && m0.source.sha256 === sha && fs.existsSync(path.join(dir, '03-build/light/content.json'));
  if (m0 && ['delivered', 'escalated'].includes(m0.state) && !opts.fresh && !cont && m0.source.sha256 === sha) { console.log(`skipped (already ${m0.state}; --continue to rebuild from its content.json, --fresh to redo): ${slug}`); return; }
  if (!cont) {
    if (fs.existsSync(dir)) fs.rmSync(dir, { recursive: true, force: true });
    const r0 = await sh('node', ['tools/new-job.mjs', pdf, slug]); if (r0.code) throw new Error(`new-job failed: ${r0.err || r0.out}`);
  }
  // the template's empty example rows (F-001 / P-001 / Q-1) are not questions: the pipeline's intake fills the map, a light job has none
  const cm = path.join(dir, 'approved-change-map.md');
  fs.writeFileSync(cm, read(cm, '').split('\n').filter((l) => !/^\| [FP]-001 \|( \|){4}/.test(l) && !/^\| Q-1 \| F-001 \| \|/.test(l)).join('\n'));
  fs.mkdirSync(path.join(dir, 'logs'), { recursive: true }); fs.mkdirSync(path.join(dir, '05-qa'), { recursive: true });
  const n = (await py('-c', 'import sys, pymupdf; print(len(pymupdf.open(sys.argv[1])))', pdf)).out.trim();
  const prev = cont ? m0 : null;
  const job = { slug, dir, meta: { ...(prev ? { calls: prev.calls, tokens_total: prev.tokens_total, tokens_run_start: prev.tokens_total, calls_run_start: prev.calls.length } : {}), slug, light: true, base_slug: base, brief, source: { path: pdf, sha256: sha }, created: new Date().toISOString(), started: new Date().toISOString(),
    state: 'running', stages: {}, ...(prev ? {} : { calls: [], tokens_total: 0 }), version: 'light', pages: Array.from({ length: +n }, (_, i) => ({ page: i + 1, tier: 'T2' })), pid: process.pid } };
  save(job);
  const L = path.join(dir, '03-build/light'), Lr = rel(L), J = rel(dir);
  const done = (state, why) => {
    Object.assign(job.meta, { state, reason: why, finished: new Date().toISOString() });
    job.meta.seconds_total = Math.round((Date.parse(job.meta.finished) - Date.parse(job.meta.started)) / 1000);
    const pdfL = path.join(L, 'light.pdf');
    if (fs.existsSync(pdfL)) {
      const d = outDir(base); fs.mkdirSync(d, { recursive: true });
      const all = readJ(WROTE, {}), mine = all[slug] || {}, name = path.basename(pdf, '.pdf'), tag = state === 'delivered' ? ' - light' : ' - light - NOT FINAL';
      for (const f of fs.readdirSync(d)) if (mine[f] && fs.statSync(path.join(d, f)).isFile() && mine[f] === md5(path.join(d, f))) fs.rmSync(path.join(d, f));
      let file = `${name}${tag}.pdf`; for (let k = 2; fs.existsSync(path.join(d, file)); k++) file = `${name}${tag} (${k}).pdf`;
      fs.copyFileSync(pdfL, path.join(d, file));
      const wc = readJ(path.join(L, 'wordcheck.json'), { pages: [] }), fit = readJ(path.join(L, 'fit.json'), []);
      const fnd = readJ(path.join(dir, '05-qa/QA-FINDINGS.json'), { findings: [] }).findings || [];
      const qa = [`# Light redesign: ${name}`, '', `State: ${state}${why ? ` (${why})` : ''}`, '', `Brief: ${JSON.stringify(Object.fromEntries(Object.entries(brief).filter(([k]) => !k.startsWith('_'))))}`, '',
        read(path.join(L, 'qa/GATES.md'), 'gates not run'), '', '## Word check (every source word on its page, nothing added)',
        ...wc.pages.map((p) => `- p${p.page}${p.ocr ? ' (OCR)' : ''}: ${p.status}${p.missing.length ? `; missing ${p.missing.join(' ')}` : ''}${p.added.length ? `; added ${p.added.join(' ')}` : ''}`),
        ...((wc.ocr_explained || []).length ? ['', 'Words the designer called OCR errors (check them on the source page):', ...wc.ocr_explained.map((x) => `- ${x}`)] : []), '',
        '## Layout vs the source (lines moved / size of text vs body text)', ...readJ(path.join(L, 'layout.json'), []).map((x) => `- p${x.page}: ${x.moved} of ${x.matched} lines moved${x.changed ? ' - LAYOUT CHANGED' : ''}; ${x.hierarchy.length} hierarchy change(s)${x.hierarchy.length ? `: ${x.hierarchy.slice(0, 4).map((h) => `"${h.text}" x${h.source} -> x${h.now}`).join('; ')}` : ''}`), '',
        // every picture of the source should be in the light page (user 2026-12-17: "we lost the image completely")
        ...(() => { const json = read(path.join(L, 'content.json'), ''), all = readJ(path.join(L, 'assets.json'), []), on = (x) => json.includes(`"${x.id}"`);
          // a cut from inside a picture (part of a background photo) counts as that picture used
          const inside = (c, x) => c.page === x.page && c.bbox[0] >= x.bbox[0] && c.bbox[1] >= x.bbox[1] && c.bbox[2] <= x.bbox[2] && c.bbox[3] <= x.bbox[3];
          const pics = all.filter((x) => ['image', 'background'].includes(x.kind) && !on(x) && !all.some((c) => c !== x && c.kind === 'image' && on(c) && inside(c, x)));
          return ['## Pictures of the source not used', ...(pics.length ? pics.map((x) => `- ${x.id} (${x.kind}, p${x.page}, ${x.w}x${x.h}pt): check it was only decoration`) : ['none']), '']; })(),
        '## Fit', ...fit.map((x) => `- p${x.page}: ${x.over ? `OVERFLOW ${x.over}pt` : 'fits'}, filled ${x.fill}%, type x${x.s}, space x${x.g}`), '',
        '## Designer remarks', ...(fnd.length ? fnd.map((f) => `- ${f.id} p${f.page} [${f.severity}] ${f.what}`) : ['none'])].join('\n') + '\n';
      fs.writeFileSync(path.join(d, `${name} - LIGHT-QA.md`), qa);
      all[slug] = { [file]: md5(path.join(d, file)), [`${name} - LIGHT-QA.md`]: md5(path.join(d, `${name} - LIGHT-QA.md`)) }; writeJ(WROTE, all);
      log(job, `output: ${rel(d)}/${file}`);
    }
    save(job); log(job, `FINISHED ${state}${why ? `: ${why}` : ''}`);
  };
  try {
    log(job, `light redesign: ${path.basename(pdf)} (${n} pages), brief ${JSON.stringify({ pages: brief.pages, illustrations: brief.illustrations, qr_style: brief.qr_style, footer: brief.footer })}`);
    if (!cont) { const x = await py('tools/light/extract.py', J); if (x.code) return done('escalated', `extract failed: ${(x.err || x.out).slice(-300)}`); log(job, x.out.trim().split('\n').pop()); }
    else log(job, 'light --continue: content.json kept, scripts only');
    const keep = brief.pages === 'all' || !Array.isArray(brief.pages) ? [] : job.meta.pages.map((p) => p.page).filter((p) => !brief.pages.includes(p));
    const size = (await py('-c', 'import sys, pymupdf; r = pymupdf.open(sys.argv[1])[0].rect; print(f"{r.width:.0f} x {r.height:.0f} pt, " + ("landscape" if r.width > r.height else "portrait"))', pdf)).out.trim();
    const task = (extra) => `Light folder: ${Lr}. Source pages: ${n}, ${size} (the template uses the same page size: plan the layout for it). The user's brief: pages to rebuild ${keep.length ? JSON.stringify(brief.pages) + ` (pages ${keep.join(', ')}: {"keep_source": true})` : 'all'}; illustrations "${brief.illustrations}"; qr_style "${brief.qr_style}"; footer_style "${brief.footer}".${brief.notes ? `\nUser's notes for this redesign: ${brief.notes}` : ''}${extra ? `\n${extra}` : ''}`;
    const tools = ['Read', 'Write', 'Edit', 'Bash(python -P -E tools/light/render.py *)', 'Bash(python -P -E tools/light/wordcheck.py *)', 'Bash(python -P -E tools/light/extract.py cut *)'];
    let a = cont ? { text: '' } : await agent(job, 'light-designer', task(''), { model: 'opus', tools, turns: 45 });
    // the designer could not show a page (an infographic no block fits): a question for the user, never flattened
    if (/^\s*blocked/i.test(a.text)) return done('needs_answer', `the designer asks: ${a.text.trim().slice(0, 600)}`);
    const check = async () => {
      const r = await py('tools/light/render.py', J); if (r.code) return `render: ${r.out.trim().split('\n').slice(-4).join(' | ')}`;
      const w = await py('tools/light/wordcheck.py', J); if (w.code) return `word check: ${w.out.trim().split('\n').filter((l) => /FAIL/.test(l)).join(' | ').slice(0, 1500)}`;
      return '';
    };
    let fault = fs.existsSync(path.join(L, 'content.json')) ? await check() : `no content.json (designer: ${a.text.slice(0, 200)})`;
    if (fault && !cont && fs.existsSync(path.join(L, 'content.json'))) {   // one repair round, with the failure named
      log(job, `light: ${fault}; one repair call`);
      a = await agent(job, 'light-designer', task(`Your content.json is written; fix it. The scripts report: ${fault}`), { model: 'opus', tools, turns: 25 });
      fault = await check();
    }
    if (fault) return done('escalated', fault);
    const qaDir = path.join(L, 'qa'), out = path.join(L, 'light.pdf');
    await py('tools/inplace/qa.py', J, out, qaDir);
    const g = await py('tools/gates.py', J, out, qaDir), gates = readJ(path.join(qaDir, 'gates.json'), {});
    job.meta.final_pdf = rel(out); job.meta.outcomes = { portal: gates.portal?.status, internal: gates.internal?.status, visual: gates.visual?.status };
    // the simple flow: content and the portal decide; design remarks travel with the file (LIGHT-QA.md)
    if (gates.portal?.status !== 'pass') return done('escalated', `portal: ${gates.portal?.verdict}`);
    // content: tools/light/wordcheck.py above is the content gate here (it reads OCR pages too; compare.mjs sees no
    // source words on a page drawn as shapes and calls every output word "extra")
    const hard = (gates.internal?.gates || []).filter((x) => x.status === 'fail' && /page count|page geometry|flagged|prohibited|links|font/i.test(x.name));
    if (hard.length) return done('escalated', hard.map((x) => `${x.name}: ${x.detail}`).join('; ').slice(0, 600));
    done('delivered', g.code ? 'design remarks in LIGHT-QA.md' : '');
  } catch (e) {
    if (e.pause) { job.meta.state = 'paused'; job.meta.reason = `${e.message} (run the same command again after the reset)`; save(job); log(job, job.meta.reason); return; }
    done('escalated', e.message);
  }
}
async function light(args) {
  const pdfs = args.filter((a) => a.toLowerCase().endsWith('.pdf')).map((p) => path.resolve(p)), opts = { fresh: args.includes('--fresh'), cont: args.includes('--continue') };
  fs.mkdirSync(JOBS, { recursive: true }); writeJ(NOMCP, { mcpServers: {} });
  const go = [], asked = [];
  for (const p of pdfs) {
    const b = await lightBrief(p);
    if (!b) asked.push(p); else if (b.go) go.push([p, b]); else console.log(`not rebuilt (go: false in ${path.basename(p, '.pdf')}.light.json): ${path.basename(p)}`);
  }
  if (asked.length) {
    // the questions, per folder, in one file (like QUESTIONS.md for client questions)
    for (const dir of [...new Set(asked.map((p) => path.dirname(p)))]) {
      const here = asked.filter((p) => path.dirname(p) === dir).map((p) => [p, readJ(p.replace(/\.pdf$/i, '.light.json'))]);
      fs.writeFileSync(path.join(dir, 'LIGHT-QUESTIONS.md'), ['# Light redesign: your answers first', '',
        'Nothing is rebuilt until you answer. For each PDF, open `<pdf>.light.json` beside it, set "go" to true (or false),',
        'choose "footer" ("strip" or "line": it is never changed without your answer) and check the other answers, then run',
        'the same command again.', '',
        ...Object.entries(LIGHT_HELP).map(([k, v]) => `- **${k}**: ${v}`), '',
        '| PDF | pages | dark pages | text drawn as shapes (OCR) | pictures |', '|---|---|---|---|---|',
        ...here.map(([p, b]) => `| ${path.basename(p)} | ${b._found.pages} | ${(b._found.dark_pages || []).join(', ') || 'none'} | ${(b._found.outlined_text_pages || []).join(', ') || 'none'} | ${b._found.pictures} |`)].join('\n') + '\n');
    }
    console.log(`\nWAITING FOR YOUR ANSWERS (light redesign is never switched on without them): ${asked.length} PDF(s)\n` + asked.map((p) => `  ${rel(p.replace(/\.pdf$/i, '.light.json'))}`).join('\n')
      + `\nQuestions: ${[...new Set(asked.map((p) => rel(path.join(path.dirname(p), 'LIGHT-QUESTIONS.md'))))].join(', ')}`);
  }
  await pool(go, 3, ([p, b]) => lightJob(p, b, opts));
  if (go.length) status();
}

let [cmd, ...rest] = process.argv.slice(2);
const real = () => fs.readdirSync(JOBS).filter((s) => !/^(regress|look|light)-/.test(s)).map((s) => readJ(path.join(JOBS, s, 'job.json'))).filter(Boolean);
if (cmd === 'learn') {
  // what was changed after the system's build (build in jobs/ vs the file now in output/), and what became of each source
  // object in that file (kept / removed / recoloured / changed): the examples the Look step is shown. 0 tokens.
  // args: parts of job names (default: every job with a file in output/). Result: tests/examples.json
  const all = [], todo = real().filter((m) => m.source?.path && target(m.slug) && (!rest.length || rest.some((a) => m.slug.includes(a))));
  await pool(todo, 4, async (m) => {
    const t = target(m.slug), b = m.final_pdf && path.join(ROOT, m.final_pdf), src = path.join(JOBS, m.slug, '00-source/source.pdf');
    const diff = !b || !fs.existsSync(b) ? 'the system build is gone (job restarted)' : (await py('tools/pagediff.py', b, t)).out.trim();
    const of = path.join(os.tmpdir(), `outcomes-${m.slug}.json`);
    const r = fs.existsSync(src) ? await py('tools/inplace/design.py', 'objects', src, of, '', t) : { code: 1, err: 'no source.pdf in the job folder' };
    const objs = r.code ? [] : readJ(of, []); fs.rmSync(of, { force: true });
    for (const o of objs) all.push({ job: m.slug, ...o });
    console.log(`\n## ${m.slug}\n${rest.length ? diff + '\n' : ''}${r.code ? `objects: ${String(r.err).trim().split('\n').pop()}` : `objects: ${objs.length}, ${objs.filter((o) => o.outcome && o.outcome !== 'kept').length} not kept in your file`}`);
  });
  const tab = {};
  for (const o of all) { const k = `${o.role}${o.off_brand ? ' (off-brand colour)' : ''}`; (tab[k] ||= {})[o.outcome || 'n/a'] = (tab[k][o.outcome || 'n/a'] || 0) + 1; }
  console.log('\n| object role | kept | removed | recoloured | changed |\n|---|---|---|---|---|');
  for (const [k, v] of Object.entries(tab).sort()) console.log(`| ${k} | ${v.kept || 0} | ${v.removed || 0} | ${v.recoloured || 0} | ${v.changed || 0} |`);
  if (!rest.length) { fs.mkdirSync(path.join(ROOT, 'tests'), { recursive: true }); writeJ(path.join(ROOT, 'tests/examples.json'), all); console.log(`\n${all.length} examples from ${todo.length} PDFs -> tests/examples.json`); }
}
if (cmd === 'look') {
  // Pilot of the Look step (SYSTEM-PLAN step 2): numbered sheets + candidate strips of the SOURCE -> one Sonnet call picks
  // an action per doubtful object; its picks are scored against what was done in the corrected file in output/.
  // args: parts of job names. Result: jobs/look-<slug>/LOOK.json and SCORE.md
  fs.mkdirSync(JOBS, { recursive: true }); writeJ(NOMCP, { mcpServers: {} });
  const todo = real().filter((m) => m.source?.path && rest.some((a) => m.slug.includes(a))), total = { n: 0, ok: 0, tok: 0 };
  await pool(todo, 5, async (m) => {
    const dir = path.join(JOBS, `look-${m.slug}`); fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(path.join(dir, 'logs'), { recursive: true });
    const src = path.join(JOBS, m.slug, '00-source/source.pdf'), t = target(m.slug), truthF = path.join(os.tmpdir(), `truth-${m.slug}.json`);
    await py('tools/inplace/design.py', 'objects', src, truthF, path.join(dir, 'sheets'), ...(t ? [t] : []));
    const truth = readJ(truthF, []); fs.rmSync(truthF, { force: true });
    writeJ(path.join(dir, 'objects.json'), truth.map(({ outcome, final_colour, ...o }) => o));   // the agent never sees what was done
    await py('tools/inplace/design.py', 'candidates', src, path.join(dir, 'objects.json'), path.join(dir, 'cand'));
    const cands = readJ(path.join(dir, 'cand/candidates.json'), []);
    const now = new Date().toISOString();
    const job = { slug: `look-${m.slug}`, dir, meta: { slug: `look-${m.slug}`, source: { path: src } /* not the batch copy: the pilot tests the eye, without the PDF's notes file */, pages: m.pages, created: now, started: now, calls: [], tokens_total: 0, stages: {}, state: 'running' } };
    save(job);
    if (!cands.length) { log(job, 'no doubtful object: no call'); return; }
    try { await agent(job, 'look', `Folder: ${rel(dir)} (${cands.length} decision(s), ${m.pages.length} page(s)). Write ${rel(dir)}/LOOK.json.`, { model: 'sonnet', tools: ['Read', 'Write'], turns: 16 }); }
    catch (e) { log(job, `look stopped: ${e.message}`); }
    const look = readJ(path.join(dir, 'LOOK.json'), null);
    const want = { keep: ['kept'], remove: ['removed'], blue: ['recoloured', 'changed'], royal: ['recoloured', 'changed'] };
    const md = [`# Look pilot: ${m.slug}`, '', `tokens ${(job.meta.tokens_total / 1000).toFixed(0)}k, target ${t ? rel(t) : 'none'}`, '', '| decision | role | members | Look | in the corrected file | match | why |', '|---|---|---|---|---|---|---|'];
    let n = 0, ok = 0;
    for (const c of cands) {
      const d = (look?.decisions || []).find((x) => x.id === c.id || (c.group && x.id === c.group));
      const outs = c.members.map((id) => truth.find((o) => o.id === id)?.outcome).filter(Boolean), cnt = {};
      for (const o of outs) cnt[o] = (cnt[o] || 0) + 1;
      const maj = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0]?.[0];
      const hit = d && maj && d.action !== 'ask' ? (d.action === 'remove') === (maj === 'removed') : null;   // removed or still there: 'recoloured' in the truth also covers the system's own colour mapping
      if (hit != null) { n++; ok += hit; }
      md.push(`| ${c.id} | ${c.role} | ${c.members.length} | ${d ? d.action + (d.confident === false ? ' (unsure)' : '') : 'NO ANSWER'} | ${maj ? `${maj} (${Object.entries(cnt).map(([k, v]) => `${k} ${v}`).join(', ')})` : 'n/a'} | ${hit == null ? '' : hit ? 'yes' : 'NO'} | ${mdCell(d?.why)} |`);
    }
    md.push('', `Agreement (removed or still there): ${ok} of ${n}`, '', '## Missed by the object list (Look)', ...((look?.missed || []).map((x) => `- p${x.page}: ${x.what}`)));
    fs.writeFileSync(path.join(dir, 'SCORE.md'), md.join('\n') + '\n'); console.log(md.join('\n'));
    total.n += n; total.ok += ok; total.tok += job.meta.tokens_total;
  });
  console.log(`\nLook pilot: agreement ${total.ok} of ${total.n} decisions over ${todo.length} PDF(s), ${(total.tok / 1000).toFixed(0)}k tokens`);
}
let regress = null;
if (cmd === 'regress') {
  // scripts only (0 tokens) on finished PDFs, each build measured against its target; args: parts of job names (default: all), --accept
  regress = real().filter((m) => m.source?.path && fs.existsSync(m.source.path) && target(m.slug) && (!rest.some((a) => !a.startsWith('--')) || rest.some((a) => !a.startsWith('--') && m.slug.includes(a))));
  console.log(`regress: ${regress.length} PDF(s) with a source and a target`);
  rest = [...regress.map((m) => m.source.path), '--scripts-only', '--regress', ...rest.filter((a) => a === '--accept')]; cmd = 'run';
}
if (cmd === 'status') status();
else if (cmd === 'light') await light(rest);
else if (cmd === 'run') {
  const flag = (k, d) => (rest.includes(k) ? rest[rest.indexOf(k) + 1] : d);
  const qcFlag = flag('--qc-limit', null);
  // a new batch run starts its own QC budget (set below from the batch, 1-20); the old log is kept
  if (fs.existsSync(QCF)) fs.renameSync(QCF, QCF.replace('.json', `-${Date.now()}.json`));
  qcRuns = 0;
  const opts = { colourScope: flag('--colour-scope', 'all'), redesign: (flag('--redesign', '') || '').split(',').filter(Boolean).map(Number),
    fresh: rest.includes('--fresh'), cont: rest.includes('--continue'), scriptsOnly: rest.includes('--scripts-only'), regress: rest.includes('--regress') };
  const pdfs = rest.filter((a, i) => a.toLowerCase().endsWith('.pdf') && !['--colour-scope', '--redesign', '--qc-limit'].includes(rest[i - 1]));
  fs.mkdirSync(JOBS, { recursive: true }); writeJ(NOMCP, { mcpServers: {} });
  const jobs = [];
  await pool(pdfs, CFG.wide, async (p) => {
    const j = await intake(path.resolve(p), opts);
    // a PDF already finished is never redone (user 2026-12-04: "dont redo old pdf"); --fresh is the only way back in
    // a job waiting for answers continues from its plan when the answers (or the notes) changed: no --fresh, no second
    // intake, proofread or advisor call (SYSTEM-PLAN step 3)
    // --continue (user 2026-12-08): an escalated job, or one delivered with design remarks, goes on from its plan and its
    // fixed settings files, as a re-answer
    if (!opts.fresh && opts.cont && ['escalated', 'delivered', 'needs_manual', 'failed'].includes(j.meta.state)) {
      const planF = path.join(j.dir, '05-qa/JOB-PLAN.json'), p = readJ(planF, null);
      if (p?.design_before_look) { delete p.design_before_look; writeJ(planF, p); }   // the settings as fixed now are the baseline
      j.meta.state = 'needs_answer'; j.meta.answers_sha = null;
    }
    if (!opts.fresh && j.meta.state === 'needs_answer' && j.meta.answers_sha !== ansSha(j.meta.source.path)) {
      for (const k of Object.keys(j.meta.stages)) if (!['intake', 'spelling', 'proofread', 'build-v1'].includes(k)) delete j.meta.stages[k];
      Object.assign(j.meta, { state: 'running', reanswer: true, reason: undefined, finished: undefined, started: new Date().toISOString(), repairs: { gate: 0, qa: 0 }, repair_rolled_back: undefined, tokens_run_start: j.meta.tokens_total || 0, calls_run_start: (j.meta.calls || []).length }); save(j);
      log(j, 'new answers: continuing from the plan (no restart)');
    }
    if (!opts.fresh && ['delivered', 'escalated', 'needs_answer', 'needs_manual', 'failed'].includes(j.meta.state)) { console.log(`skipped (already ${j.meta.state}${j.changed ? '; NOTE: the source PDF has changed since, use --fresh to redo it' : ''}): ${j.slug}`); return; }
    jobs.push(j); log(j, `intake done (${j.meta.stages.intake.seconds}s)`);
  });
  if (!opts.regress) questions(jobs);
  const heavy = (j) => j.meta.pages.some((p) => p.tier !== 'T0' || p.confidence === 'low');
  const lanes = { wide: jobs.filter((j) => !heavy(j)), narrow: jobs.filter(heavy) };
  // QC budget, decided by rule (no model call): every job gets its QA plus up to 3 rechecks for the QA loop (heavy jobs
  // 4). Clamped to 1-20 (user); --qc-limit overrides (also clamped). The loop stops earlier when a round fixes nothing.
  const need = jobs.reduce((n, j) => n + (heavy(j) ? 5 : 4), 0);
  CFG.qcLimit = Math.max(1, Math.min(20, Number(qcFlag ?? need) || 1));
  console.log(`QC budget for this batch: ${CFG.qcLimit} (${qcFlag ? '--qc-limit' : `${jobs.length} jobs, ${lanes.narrow.length} heavy`})`);
  writeJ(path.join(JOBS, 'BATCH-PLAN.json'), { at: new Date().toISOString(), qc_budget: CFG.qcLimit, limits: { wide: CFG.wide, narrow: CFG.narrow }, lanes: Object.fromEntries(Object.entries(lanes).map(([k, v]) => [k, v.map((j) => ({ job: j.slug, reason: heavy(j) ? 'T2/manual or low-confidence pages' : 'all T0, high confidence' }))])) });
  for (const j of jobs) {   // a resumed job: back to running under this process (finished jobs keep their state)
    if (!['delivered', 'escalated', 'needs_answer', 'needs_manual', 'failed', 'scripts-only'].includes(j.meta.state)) Object.assign(j.meta, { state: 'running', reason: undefined, stopped: undefined });
    j.meta.pid = process.pid; j.meta.started = j.meta.started || new Date().toISOString(); save(j);
  }
  running = jobs;
  await Promise.all([pool(lanes.wide, CFG.wide, runJob), pool(lanes.narrow, CFG.narrow, runJob)]);
  if (!regress) questions(jobs);   // again after the builds: off-sheet names are found by the content check (user 2026-12-09)
  status();
  if (regress) {
    const BASE = path.join(ROOT, 'tests/regress-baseline.json'), base = readJ(BASE, {}), now = {};
    const md = ['# Regression: scripts-only builds against their targets', '', 'score = mean % of each page that differs from the target (0 = same pictures). Lower is better.', '', '| job | score | baseline | change | worst pages |', '|---|---|---|---|---|'];
    for (const j of jobs) {
      const slug = j.slug.replace(/^regress-/, ''), b = j.meta.final_pdf && path.join(ROOT, j.meta.final_pdf);
      if (!b || !fs.existsSync(b)) { md.push(`| ${slug} | no build | ${base[slug] ?? ''} | WORSE | ${(j.meta.reason || '').slice(0, 120)} |`); now[slug] = 100; continue; }
      const out = path.join(j.dir, 'pagediff.json'); await py('tools/pagediff.py', b, target(slug), out);
      const r = readJ(out); now[slug] = r.score; const d = base[slug] == null ? null : +(r.score - base[slug]).toFixed(2);
      md.push(`| ${slug} | ${r.score} | ${base[slug] ?? 'new'} | ${d == null ? '' : d > 0.3 ? `WORSE +${d}` : d < -0.3 ? `better ${d}` : 'same'} | ${[...r.pages].sort((x, y) => y.changed - x.changed).slice(0, 3).filter((x) => x.changed >= 0.5).map((x) => `p${x.page} ${x.changed}%`).join(', ')} |`);
    }
    fs.writeFileSync(path.join(JOBS, 'REGRESS.md'), md.join('\n') + '\n'); console.log(md.join('\n'));
    if (rest.includes('--accept')) { fs.mkdirSync(path.dirname(BASE), { recursive: true }); writeJ(BASE, { ...base, ...now }); console.log(`baseline saved: ${rel(BASE)}`); }
    else if (md.some((l) => l.includes('WORSE'))) process.exitCode = 1;
  }
} else if (!['learn', 'look'].includes(cmd)) console.log('Usage: node tools/job.mjs run <pdf...> [--colour-scope all|none] [--redesign 2,4] [--qc-limit N (1-20; default: set per batch)] [--fresh] [--scripts-only] | light <pdf...> [--fresh|--continue] (asks first: <pdf>.light.json) | status | learn <job...> | regress [job...] [--accept]');
