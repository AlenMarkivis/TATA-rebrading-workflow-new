#!/usr/bin/env node
// Coordinator (FINAL-PLAN §5): runs each PDF through the pipeline with scripts and short role calls. No chat session.
//   node tools/job.mjs run <pdf...> [--colour-scope all|none] [--redesign 2,4] [--qc-limit N (1-20; default: set per batch)]
//   node tools/job.mjs status
// Per job: intake -> proofread (Sonnet x1) -> auto build v1 -> scripts plan + advisor (Opus, if decisions) -> script v2
// -> [builder rounds until the gates pass] -> QA (Opus) -> [repair QA findings -> gates -> recheck (Opus), until none open] -> deliver / ask.
// Loops, not a fixed number of rounds (user 2026-12-04). Stops enforced here, not by agents: a round that fixes nothing
// (the job reports its blocker), 10M tokens per job, QC runs (QA + recheck) across the whole run <= --qc-limit.
// State, usage and timings: jobs/<slug>/job.json.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const JOBS = path.join(ROOT, 'jobs');
const CFG = { models: { sonnet: 'claude-sonnet-5-5', opus: 'claude-opus-5-5', design: 'claude-opus-4-8' }, tokenCap: 10_000_000, qcLimit: 20, wide: Math.max(1, Math.min(6, Math.floor(os.cpus().length / 2))), narrow: 2 };
const PY = ['python', '-P', '-E'];
// Windows: npm installs claude as a .cmd shim, which spawn() can't run without a shell
const CLAUDE = process.platform === 'win32' ? path.join(process.env.APPDATA || '', 'npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe') : 'claude';
const NOMCP = path.join(JOBS, '.nomcp.json');
const rel = (p) => path.relative(ROOT, p).replaceAll('\\', '/');
const read = (f, d = null) => (fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : d);
const readJ = (f, d = null) => (fs.existsSync(f) ? JSON.parse(fs.readFileSync(f, 'utf8')) : d);
const writeJ = (f, o) => fs.writeFileSync(f, JSON.stringify(o, null, 1));

function sh(cmd, args, { input, ok = [0] } = {}) {
  return new Promise((res) => {
    const p = spawn(cmd === 'claude' ? CLAUDE : cmd, args, { cwd: ROOT, windowsHide: true });
    p.on('error', (e) => res({ code: -1, out: '', err: String(e), ok: false }));
    let out = '', err = '';
    p.stdout.on('data', (d) => (out += d)); p.stderr.on('data', (d) => (err += d));
    if (input != null) { p.stdin.write(input); p.stdin.end(); }
    p.on('close', (code) => res({ code, out, err, ok: ok.includes(code) }));
  });
}
const py = (...a) => sh(PY[0], [...PY.slice(1), ...a]);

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
async function agent(job, role, task, { model, tools, turns }) {
  const used = job.meta.tokens_total || 0;
  if (used >= CFG.tokenCap) throw Object.assign(new Error(`token cap ${CFG.tokenCap} reached (${used})`), { escalate: true });
  // the user's notes for this PDF (<pdf>.notes.md beside the source), given to every role
  const notes = read(job.meta.source.path.replace(/\.pdf$/i, '.notes.md'));
  const prompt = [read(path.join(ROOT, 'team/common.md')), read(path.join(ROOT, `team/${role}.md`)), `# Task\nJob: ${rel(job.dir)}\n${task}`,
    ...(notes ? [`# User notes for this PDF (they override the defaults where they conflict)\n${notes}`] : [])].join('\n\n');
  const args = ['-p', '--model', CFG.models[model], '--output-format', 'json', '--max-turns', String(turns), '--setting-sources', 'project',
    '--strict-mcp-config', '--mcp-config', NOMCP, '--disable-slash-commands', '--no-session-persistence', '--permission-mode', 'acceptEdits',
    '--tools', tools.length ? tools.map((t) => t.split('(')[0]).filter((v, i, a) => a.indexOf(v) === i).join(',') : '',
    ...(tools.length ? ['--allowedTools', tools.join(',')] : [])];
  const t0 = Date.now();
  const r = await sh('claude', args, { input: prompt });
  let d = {}; try { d = JSON.parse(r.out); } catch { d = { is_error: true, result: (r.err || r.out).slice(-500) }; }
  const mu = Object.values(d.modelUsage || {});
  const sum = (k) => mu.reduce((s, m) => s + (m[k] || 0), 0);
  const tok = { input: sum('inputTokens'), cache_write: sum('cacheCreationInputTokens'), cache_read: sum('cacheReadInputTokens'), output: sum('outputTokens') };
  tok.total = tok.input + tok.cache_write + tok.cache_read + tok.output;
  const call = { role, model: CFG.models[model], turns: d.num_turns ?? null, tokens: tok, cost_usd: d.total_cost_usd ?? null, seconds: Math.round((Date.now() - t0) / 1000), ok: !d.is_error && r.code === 0, subtype: d.subtype };
  job.meta.calls.push(call); job.meta.tokens_total = used + tok.total; save(job);
  log(job, `${role} (${model}): ${call.turns} turns, ${(tok.total / 1000).toFixed(0)}k tokens, ${call.seconds}s${call.ok ? '' : ` ERROR ${d.subtype || ''} ${String(d.result || '').slice(0, 200)}`}`);
  return { ok: call.ok, text: String(d.result || '') };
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
async function intake(pdf, opts) {
  const slug = path.basename(pdf, '.pdf').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
  const dir = path.join(JOBS, slug);
  const job = { slug, dir, meta: readJ(path.join(dir, 'job.json')) };
  if (!job.meta) {
    const t0 = Date.now();
    if (!fs.existsSync(dir)) { const r = await sh('node', ['tools/new-job.mjs', pdf, slug]); if (r.code) throw new Error(`new-job failed: ${r.err || r.out}`); }
    for (const d of ['02-inplace', '05-qa', 'logs']) fs.mkdirSync(path.join(dir, d), { recursive: true });
    job.meta = { slug, source: { path: pdf, sha256: crypto.createHash('sha256').update(fs.readFileSync(pdf)).digest('hex') }, created: new Date().toISOString(),
      colour_scope: opts.colourScope, redesign: opts.redesign, features: { levels: {} }, rule_set: crypto.createHash('sha256').update(read(path.join(ROOT, 'rules/auto-rules.json'))).digest('hex').slice(0, 12),
      state: 'running', stages: {}, repairs: { gate: 0, qa: 0 }, calls: [], tokens_total: 0, version: null, pages: [] };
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
const t2Pages = (job) => job.meta.pages.filter((p) => p.tier === 'T2').map((p) => p.page);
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
  if (pdf.includes('04-assembly')) await py('tools/inplace/qa.py', job.dir, pdf, qa);
  await py('tools/gates.py', job.dir, pdf, qa);
  await py('tools/packet.py', job.dir, pdf, qa);
  const g = readJ(path.join(qa, 'gates.json'));
  job.meta.version = v; job.meta.final_pdf = rel(pdf); job.meta.outcomes = { portal: g.portal.status, internal: g.internal.status, visual: g.visual.status };
  // what a repair can fix: every failing gate except open client questions; portal findings that come from Flagged rows
  g.fixable = g.internal.gates.filter((x) => x.status === 'fail' && x.name !== 'flagged items answered');
  if (g.portal.status === 'fail' && g.portal.blocking.some((b) => !b.expected)) g.fixable.push({ name: 'portal', detail: g.portal.blocking.filter((b) => !b.expected).map((b) => `${b.severity} ${b.rule} p${b.page}: ${b.message}`).join('; ') });
  save(job); log(job, `${v}: portal ${g.portal.status}, internal ${g.internal.status}, visual ${g.visual.status}, fixable ${g.fixable.length}`);
  return g;
}
const failText = (g) => g.fixable.map((x) => `- ${x.name}: ${x.detail}`).join('\n');

// ---------- the pipeline for one job
async function runJob(job) {
  const J = job.dir, R = rel(J);
  try {
    await stage(job, 'proofread', async () => {
      const lines = (await py('-c', `import sys,json;sys.path.insert(0,'tools/inplace');from grammar_scan import lines_of;print('\\n'.join(f"{l} {'[P] ' if p else ''}{t}" for _,l,t,p in lines_of(r'${path.join(J, '00-source/source.pdf')}')))`)).out;
      const cands = read(path.join(J, '01-analysis/grammar-candidates.json'));
      const r = await agent(job, 'proofreader', `Document lines:\n${lines}\n\nGrammar candidates (script):\n${cands}`, { model: 'sonnet', tools: [], turns: 1 });
      const m = r.text.match(/\{[\s\S]*\}/); const f = path.join(J, '01-analysis/proofread-reply.json');
      fs.writeFileSync(f, m ? m[0] : '{}');
      const a = await py('tools/plan_apply.py', 'proof', J, f); log(job, a.out.trim() || a.err.trim());
    });
    await stage(job, 'build-v1', async () => { await sh('bash', ['tools/inplace/run.sh', job.slug, 'v1']); return (await check(job, 'v1')).fixable.length; });
    await stage(job, 'advisor', async () => {
      const g = readJ(path.join(J, job.meta.final_pdf.includes('04-') ? '04-assembly/qa/gates.json' : '02-inplace/qa/gates.json'));
      const tri = readJ(path.join(J, '01-analysis/triage.json'));
      // the scripts' plan first (triage-proven fit options, light washes/panels): the advisor reviews it, never starts blank
      const design = JSON.parse((await py('tools/inplace/design.py', 'propose', path.join(J, '02-inplace/v1-text.pdf'))).out || '{}');
      const planF = path.join(J, '05-qa/JOB-PLAN.json');
      writeJ(planF, { tiers: Object.fromEntries(tri.pages.map((p) => [String(p.page), p.tier])), fit: job.meta.fit_options || {}, colours: {}, design, answered: {}, builder: [], qa_watch: [], by: 'scripts' });
      const flaggedColours = /Flagged colours.*?:\*\* (?!none)/.test(read(path.join(J, '01-analysis/colour-proposal.md'), ''));
      const need = tri.pages.some((p) => p.tier !== 'T0' || p.confidence === 'low') || flaggedColours || g.needs_answer || Object.keys(job.meta.fit_options).length || design.remove?.length || design.card?.length
        || fs.existsSync(job.meta.source.path.replace(/\.pdf$/i, '.notes.md')); // the user's notes are design decisions
      let res = 'skipped';
      if (need) {
        const before = read(planF);
        const r = await agent(job, 'advisor', 'Review and edit 05-qa/JOB-PLAN.json (pre-filled by the scripts).', { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Bash(python -P -E tools/zoom.py *)'], turns: 14 });
        let ok = true; try { JSON.parse(read(planF)); } catch { ok = false; fs.writeFileSync(planF, before); }
        res = r.ok && ok ? 'plan' : 'scripts plan (advisor failed)';
      } else log(job, 'advisor skipped: no open decisions');
      // the user's answers (<pdf>.answers.json beside the source) win over the advisor's plan
      const ans = readJ(job.meta.source.path.replace(/\.pdf$/i, '.answers.json'), {});
      if (ans.colours) { const p = readJ(planF); p.colours = { ...p.colours, ...ans.colours }; writeJ(planF, p); }
      const a = await py('tools/plan_apply.py', 'plan', J); log(job, a.out.trim() || a.err.trim());
      if (ans.colours || ans.rows) {   // answered: Flagged rows become Approved, their questions (and colour questions) are closed
        const cf = path.join(J, 'approved-change-map.md'); const done = new Map(); const by = 'answered by the user 2026-12-04';
        const md = read(cf).split('\n').map((l) => {   // F- rows come before the Q- rows that point at them
          const c = l.split('|').map((x) => x.trim());
          if (/^F-\d+$/.test(c[1]) && c[9] === 'Flagged' && ans.rows?.[c[4]] != null) {
            done.set(c[1], ans.rows[c[4]]); c[5] = ans.rows[c[4]]; c[7] = `${c[7]}; ${by}`; c[9] = 'Approved'; return c.join(' | ').trim();
          }
          const hex = c[3]?.match(/^Colour (#[0-9A-F]{6}) /)?.[1];
          const a = done.get(c[2]) ?? ans.colours?.[hex];
          if (/^Q-\d+$/.test(c[1]) && /^OPEN/i.test(c[4] || '') && a != null) { c[4] = `${a} (${by})`; return c.join(' | ').trim(); }
          return l;
        });
        fs.writeFileSync(cf, md.join('\n')); log(job, `answers applied: ${done.size} row(s), colours ${Object.keys(ans.colours || {}).length}`);
      }
      job.meta = readJ(path.join(J, 'job.json'));
      return res;
    });
    // a page triage sent to manual (no reliable automatic route) blocks delivery: stop before builder and QA tokens are spent
    const manual = job.meta.pages.filter((p) => p.tier === 'manual').map((p) => p.page);
    if (manual.length) return finish(job, 'needs_manual', `page(s) ${manual.join(', ')} need a manual rebuild (see 01-analysis/triage.md); the in-place pages are in 02-inplace/v1.pdf`);
    if (t2Pages(job).length) await stage(job, 't2', async () => {
      const pages = t2Pages(job).join(',');
      let r = await py('tools/t2.py', J, pages); log(job, r.out.trim().split('\n').pop() || r.err.slice(-200));
      await agent(job, 'patcher', `T2 pages: ${pages}. Rebuild command: python -P -E tools/t2.py ${R} ${pages}`, { model: 'sonnet', tools: ['Read', 'Edit', 'Write', `Bash(python -P -E tools/t2.py *)`, 'Bash(python -P -E -c *)'], turns: 20 });
      if (!fs.existsSync(path.join(J, '03-build/t2.pdf'))) throw Object.assign(new Error('T2 build produced no PDF'), { escalate: true });
    });
    // serious design issues -> the one builder round runs on Opus 4.8 (user, 2026-12-04); otherwise Sonnet
    const build = async (v, task, serious = false) => {
      if (serious) log(job, `${v}: serious design issues: builder on ${CFG.models.design}`);
      await agent(job, 'builder', `Version to build: ${v} (bash tools/inplace/run.sh ${job.slug} ${v}).\n${task}`, { model: serious ? 'design' : 'sonnet', tools: ['Read', 'Edit', 'Write', 'Glob', `Bash(bash tools/inplace/run.sh ${job.slug} *)`, 'Bash(python -P -E tools/*)'], turns: 20 });
      if (!fs.existsSync(path.join(J, `02-inplace/${v}.pdf`))) await sh('bash', ['tools/inplace/run.sh', job.slug, v]); // the builder must not skip the build
      return check(job, v);
    };
    let g = await stage(job, 'build-v2', async () => { await sh('bash', ['tools/inplace/run.sh', job.slug, 'v2']); return (await check(job, 'v2')).fixable.length; });
    // loop until it passes (user 2026-12-04: no fixed number of repair rounds; quality, time and tokens are what count).
    // A round that fixes nothing stops the job with its blocker (often a wrong check: for us to fix, not the builder);
    // the 10M token cap in agent() is the hard stop.
    const nextV = () => `v${parseInt(String(job.meta.version).slice(1), 10) + 1}`;
    while (g > 0) {
      const v = nextV();
      const g2 = await check(job, job.meta.version);
      // serious = a design gate (contrast worse than the source, palette, link areas, overlap) still fails
      const serious = g2.fixable.some((x) => /contrast|palette|link areas|overlap/i.test(x.name));
      const n = await stage(job, `build-${v}`, async () => {
        job.meta.repairs.gate++; save(job);
        return (await build(v, `The plan (05-qa/JOB-PLAN.json) is already applied. Fix these failing gates:\n${failText(g2)}`, serious)).fixable.length;
      });
      if (n >= g) return finish(job, 'escalated', `gates: round ${v} fixed nothing (${n} left): ${failText(await check(job, job.meta.version)).slice(0, 600)}`);
      g = n;
    }
    const ok = await stage(job, 'qa', async () => {
      if (!takeQcRun(job, 'qa')) return 'limit';
      fs.rmSync(path.join(J, '05-qa/QA-FINDINGS.json'), { force: true });
      await agent(job, 'qa', `Output PDF: ${job.meta.final_pdf}. Sheets: ${rel(path.dirname(path.join(ROOT, job.meta.final_pdf)))}/qa/sheet-pNN.png (for T0 jobs 02-inplace/qa).`, { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Glob', 'Bash(python -P -E tools/zoom.py *)'], turns: 22 });
      return fs.existsSync(path.join(J, '05-qa/QA-FINDINGS.json')) ? 'done' : 'no findings file';
    });
    if (ok === 'limit') return finish(job, 'escalated', `QC run limit (${CFG.qcLimit}) reached before QA`);
    if (ok !== 'done') return finish(job, 'escalated', 'QA wrote no findings file');
    const fixable = () => (readJ(path.join(J, '05-qa/QA-FINDINGS.json'), { findings: [] }).findings || []).filter((f) => f.status === 'open' && ['critical', 'major'].includes(f.severity) && !/user/i.test(f.fix_via || ''));
    // QA loop: fix every open critical/major finding -> gates -> recheck, until none is left or a round fixes nothing
    for (let open = fixable().length, r = 1; open > 0; r++) {
      const v = nextV();
      await stage(job, `repair-qa-${r}`, async () => {
        job.meta.repairs.qa = r; save(job);
        const list = fixable().map((f) => `- ${f.id} p${f.page} [${f.severity}] ${f.what} (where: ${f.where}; fix via ${f.fix_via})`).join('\n');
        // serious = an open critical/major QA finding fixed through design settings (not wording or the user)
        await build(v, `REPAIR (QA findings). Fix ALL of these through the settings, then make sure the gates still pass:\n${list}`, fixable().some((f) => /design|colour|T2/i.test(f.fix_via || '')));
      });
      const rc = await stage(job, `recheck-${r}`, async () => {
        if (!takeQcRun(job, 'recheck')) return 'limit';
        await agent(job, 'recheck', `Output PDF: ${job.meta.final_pdf}. Changed in the repair: see 02-inplace/BUILD-NOTES.md.`, { model: 'opus', tools: ['Read', 'Write', 'Edit', 'Glob', 'Bash(python -P -E tools/zoom.py *)'], turns: 12 });
        return 'done';
      });
      if (rc === 'limit') return finish(job, 'escalated', `QC run limit (${CFG.qcLimit}) reached before recheck ${r}`);
      const now = fixable().length;
      if (now >= open) return finish(job, 'escalated', `QA round ${r} fixed nothing: ${fixable().map((f) => `${f.id} p${f.page} ${f.what}`).join('; ').slice(0, 600)}`);
      open = now;
    }
    const final = await check(job, job.meta.version);
    const open = fixable();
    if (final.fixable.length || open.length || final.visual.status !== 'pass') return finish(job, 'escalated', `after the QA loop: ${final.fixable.length} gate failures, ${open.length} open QA findings`);
    if (final.needs_answer) return finish(job, 'needs_answer', 'ready except open client questions (delivery blocked until answered)');
    return finish(job, 'delivered');
  } catch (e) {
    return finish(job, e.escalate ? 'escalated' : 'failed', e.message);
  }
}

function finish(job, state, why = '') {
  job.meta.state = state; job.meta.reason = why; job.meta.finished = new Date().toISOString();
  job.meta.seconds_total = Math.round((Date.parse(job.meta.finished) - Date.parse(job.meta.started || job.meta.created)) / 1000);
  if (state === 'delivered') {
    const d = path.join(ROOT, 'delivery', job.slug); fs.mkdirSync(d, { recursive: true });
    fs.copyFileSync(path.join(job.dir, '00-source/source.pdf'), path.join(d, `original - ${job.slug}.pdf`));
    fs.copyFileSync(path.join(ROOT, job.meta.final_pdf), path.join(d, `updated ${job.meta.version} - ${job.slug}.pdf`));
    const qa = path.dirname(path.join(ROOT, job.meta.final_pdf));
    fs.writeFileSync(path.join(d, `QA - ${job.meta.version}.md`), [read(path.join(qa, 'qa/GATES.md'), ''), '## Visual QA', '```json', read(path.join(job.dir, '05-qa/QA-FINDINGS.json'), '{}'), '```'].join('\n'));
  }
  save(job); log(job, `FINISHED ${state}${why ? `: ${why}` : ''}`);
  return job;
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
  const rows = fs.readdirSync(JOBS).filter((s) => fs.existsSync(path.join(JOBS, s, 'job.json'))).map((s) => readJ(path.join(JOBS, s, 'job.json')));
  for (const m of rows) if (m.state === 'running' && !alive(m.pid)) {
    markStopped(m, 'coordinator process ended'); writeJ(path.join(JOBS, m.slug, 'job.json'), m);
  }
  const md = ['# Jobs', '', `QC runs used: ${readJ(QCF, { count: 0 }).count ?? 0} / ${CFG.qcLimit}`, '', '| job | state | version | portal | internal | visual | tokens | calls | time | reason |', '|---|---|---|---|---|---|---|---|---|---|'];
  for (const m of rows) md.push(`| ${m.slug} | ${m.state} | ${m.version ?? ''} | ${m.outcomes?.portal ?? ''} | ${m.outcomes?.internal ?? ''} | ${m.outcomes?.visual ?? ''} | ${((m.tokens_total || 0) / 1e6).toFixed(2)}M | ${m.calls.length} | ${m.seconds_total ?? ''}s | ${m.reason ?? ''} |`);
  const qs = rows.flatMap((m) => (read(path.join(JOBS, m.slug, 'approved-change-map.md'), '').split('\n').filter((l) => /^\| Q-\d+ .*\| OPEN/.test(l)).map((l) => `- ${m.slug}: ${l}`)));
  md.push('', '## Open client questions (all jobs, asked once)', ...(qs.length ? qs : ['none']));
  fs.writeFileSync(path.join(JOBS, 'STATUS.md'), md.join('\n') + '\n'); console.log(md.join('\n'));
}

const [cmd, ...rest] = process.argv.slice(2);
if (cmd === 'status') status();
else if (cmd === 'run') {
  const flag = (k, d) => (rest.includes(k) ? rest[rest.indexOf(k) + 1] : d);
  const qcFlag = flag('--qc-limit', null);
  // a new batch run starts its own QC budget (set below from the batch, 1-20); the old log is kept
  if (fs.existsSync(QCF)) fs.renameSync(QCF, QCF.replace('.json', `-${Date.now()}.json`));
  qcRuns = 0;
  const opts = { colourScope: flag('--colour-scope', 'all'), redesign: (flag('--redesign', '') || '').split(',').filter(Boolean).map(Number) };
  const pdfs = rest.filter((a, i) => a.toLowerCase().endsWith('.pdf') && !['--colour-scope', '--redesign', '--qc-limit'].includes(rest[i - 1]));
  fs.mkdirSync(JOBS, { recursive: true }); writeJ(NOMCP, { mcpServers: {} });
  const jobs = [];
  await pool(pdfs, CFG.wide, async (p) => { const j = await intake(path.resolve(p), opts); jobs.push(j); log(j, `intake done (${j.meta.stages.intake.seconds}s)`); });
  const heavy = (j) => j.meta.pages.some((p) => p.tier !== 'T0' || p.confidence === 'low');
  const lanes = { wide: jobs.filter((j) => !heavy(j)), narrow: jobs.filter(heavy) };
  // QC budget, decided by rule (no model call): every job gets its QA plus up to 3 rechecks for the QA loop (heavy jobs
  // 4). Clamped to 1-20 (user); --qc-limit overrides (also clamped). The loop stops earlier when a round fixes nothing.
  const need = jobs.reduce((n, j) => n + (heavy(j) ? 5 : 4), 0);
  CFG.qcLimit = Math.max(1, Math.min(20, Number(qcFlag ?? need) || 1));
  console.log(`QC budget for this batch: ${CFG.qcLimit} (${qcFlag ? '--qc-limit' : `${jobs.length} jobs, ${lanes.narrow.length} heavy`})`);
  writeJ(path.join(JOBS, 'BATCH-PLAN.json'), { at: new Date().toISOString(), qc_budget: CFG.qcLimit, limits: { wide: CFG.wide, narrow: CFG.narrow }, lanes: Object.fromEntries(Object.entries(lanes).map(([k, v]) => [k, v.map((j) => ({ job: j.slug, reason: heavy(j) ? 'T2/manual or low-confidence pages' : 'all T0, high confidence' }))])) });
  for (const j of jobs) {   // a resumed job: back to running under this process (finished jobs keep their state)
    if (!['delivered', 'escalated', 'needs_answer', 'needs_manual', 'failed'].includes(j.meta.state)) Object.assign(j.meta, { state: 'running', reason: undefined, stopped: undefined });
    j.meta.pid = process.pid; j.meta.started = j.meta.started || new Date().toISOString(); save(j);
  }
  running = jobs;
  await Promise.all([pool(lanes.wide, CFG.wide, runJob), pool(lanes.narrow, CFG.narrow, runJob)]);
  status();
} else console.log('Usage: node tools/job.mjs run <pdf...> [--colour-scope all|none] [--redesign 2,4] [--qc-limit N (1-20; default: set per batch)] | status');
