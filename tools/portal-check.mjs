#!/usr/bin/env node
// Runs the PORTAL's own QC rulebook (automated checks/qcRules.ts) on our output, compared with the
// source, and gives the verdict the portal will give: PASS / PASS WITH CORRECTIONS / HOLD FOR REVIEW /
// FAIL / NOT CHECKED (THIRD-PARTY). Also checks the PDF title/author for legacy names.
// Usage: node tools/portal-check.mjs <source extract.json> <output extract.json> <out.md> [approved-change-map.md]
// With the change map, a finding whose text is an Approved row's "Proposed" or a FLAG row's
// "Original" is marked as expected (we kept or chose it on purpose); the verdict is still the portal's.
import fs from 'node:fs';
import { readJSON, mdEsc, readChangeMap } from './lib/common.mjs';
import { loadPortal, portalPages } from './lib/portal.mjs';

const [srcFile, outFile, mdFile, mapFile] = process.argv.slice(2);
if (!mdFile) { console.error('Usage: portal-check.mjs <source extract.json> <output extract.json> <out.md> [approved-change-map.md]'); process.exit(1); }

const { rules, names } = await loadPortal();
const src = readJSON(srcFile);
const out = readJSON(outFile);
const pages = portalPages(out);
const original = portalPages(src);

const res = rules.rulebookFindings({ pages, original });

// Document properties: the portal checks title and author for old names.
const propHits = [];
for (const [label, value] of [['Title', out.info?.Title], ['Author', out.info?.Author]]) {
  if (!value) continue;
  const hit = rules.scanPage({ page: 0, text: String(value) }).filter((h) => h.kind === 'legacy' || h.kind === 'remove' || h.rule === 'R-8.8');
  for (const h of hit) propHits.push({ rule: h.rule, severity: h.severity, source: 'rules', category: 'NAMING', message: `PDF ${label} property: ${h.issue}`, excerpt: String(value), match: h.match, ...(h.fix ? { fix: h.fix } : {}) });
}
const findings = [...propHits, ...res.findings];
const verdict = rules.qcVerdict(findings, res.ownership);
const counts = rules.severityCounts(findings);

// What we decided on purpose (helps the QC pass explain REVIEW items to the client).
const words = (t) => t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const expected = new Set(), flagged = new Set(), kept = [];
let renames = 0;   // approved rows that change words
if (mapFile && fs.existsSync(mapFile)) {
  for (const r of readChangeMap(mapFile)) {
    if (/approved/i.test(r.status) && r.original !== r.proposed) renames++;
    if (/approved/i.test(r.status) && r.proposed) expected.add(r.proposed.toLowerCase());
    // rows the scripts protected under rules/01 (never a row an agent added: that would let a repair hide a legacy name)
    // + automap's URL rows (golden rule 2, decisions 2026-12-07: "visit kaleyra.com" stays; us-guide-to-mms 2026-12-10)
    if (/protect/i.test(r.status) && r.type === 'PROTECTED' && (r.source === 'rules/01' || (r.source === 'CLAUDE.md golden rule 2' && /inside a URL/.test(r.reason))) && r.original) kept.push({ page: r.page, text: words(r.original) });
    // a name the user answered "keep" (job.mjs writes "answered by the user" on the row; Schindler 2026-12-08 JAMVEE note)
    else if (/approved/i.test(r.status) && r.original && r.original === r.proposed && /answered by the user/i.test(r.reason)) kept.push({ page: r.page, text: words(r.original) });
    if (/flag/i.test(r.status) && r.original) { expected.add(r.original.toLowerCase()); flagged.add(r.original.toLowerCase()); }
  }
}
// a flagged name inside a longer match is the flagged item too (practo 2026-12-07: Flagged "Kaleyra", portal "Tata Communications Kaleyra")
const isExpected = (f) => f.match && ([...expected].some((e) => e.includes(f.match.toLowerCase()))
  || [...flagged].some((e) => ` ${f.match.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ')} `.includes(` ${e.replace(/[^\p{L}\p{N}]+/gu, ' ').trim()} `)));

// placeholder digits already in the source (ten-questions 2026-12-09: sample numbers "(833) XXXX 0011") are numbers we never change
// a "sentence breaks" hit whose passage reads the same in the source is the source's text (threat-report jan-mar-25 p7
// 2026-12-11: "SharePoint, and .NET Framework"); a break our rename made is not in the source, so it still blocks
const sq = (t) => (t || '').replace(/[…\s]+/g, ' ').trim();
const inSource = (f) => f.excerpt && original.some((p) => p.page === f.page && sq(p.text).includes(sq(f.excerpt)));
// a legacy name found on the page only inside email addresses ("MES@tatacommunications.com") is a real mailbox: kept (user
// 2026-12-14, decisions.md; automap sees no row for a token the name map has no alias for: broadcast case studies 2026-12-15)
const inEmailOnly = (f) => {
  if (f.rule !== 'R-3.1' || !f.match || !f.page) return false;
  const t = pages.find((p) => p.page === f.page)?.text || '', rx = /[\w.+-]+@[\w-]+(\.[\w-]+)+/g, has = (s) => ` ${words(s)} `.includes(` ${words(f.match)} `);
  return has((t.match(rx) || []).join(' ')) && !has(t.replace(rx, ' '));
};
// "No changes made" is right when the user kept the only old name (hubspot-inbound 2026-12-15 "(formerly The Switch)")
const keptAll = (f) => f.rule === 'R-C.13' && kept.length > 0 && !flagged.size && !renames;
// the portal's match can carry the company name before the kept name (customer-experiences-connected-customers 2026-12-18:
// quote "Tata Communications InstaCC™", Protected row "InstaCC™"): the company name is never the legacy part
const isAccepted = (f) => keptAll(f) || inEmailOnly(f) || (f.rule === 'R-8.9' && f.origin === 'PRE-EXISTING') || (f.rule === 'R-6.2' && f.origin === 'PRE-EXISTING' && inSource(f)) || !!f.match && kept.some((k) => (!f.page || k.page === f.page) && ` ${k.text} `.includes(` ${words(f.match).replace(/^tata communications /, '')} `));

const s = res.summary;
let md = `# Portal rulebook check (rulebook ${rules.RULEBOOK_VERSION}, name map ${names.NAME_MAP_VERSION})\n\n`;
md += `**Portal verdict: ${verdict}**  ·  BLOCKER ${counts.BLOCKER} · MAJOR ${counts.MAJOR} · REVIEW ${counts.REVIEW} · MINOR ${counts.MINOR}\n\n`;
md += `Ownership: ${res.ownership} (${res.evidence.join('; ')})\n\n`;
if (s.legacyInOriginal !== null) md += `Legacy names: ${s.legacyInOriginal} in source, ${s.legacyReplaced} replaced, ${s.legacyNotReplaced} not replaced · new issues introduced: ${s.introduced} · pre-existing: ${s.preExisting}\n\n`;
md += `BLOCKER or MAJOR = the portal fails the file: fix before delivery, or (if a rule here conflicts with our brief) raise it with the user. REVIEW = a person at the portal decides: make sure CHANGE-LOG / PENDING-CLIENT-ANSWERS explains it. MINOR = correction.\n\n`;
if (findings.length) {
  md += `| Sev | Rule | Page | Origin | Found | Issue | Fix | Ours? |\n|---|---|---|---|---|---|---|---|\n`;
  for (const f of findings) md += `| ${f.severity ?? ''} | ${f.rule ?? ''} | ${f.page ?? ''} | ${f.origin ?? ''} | ${mdEsc(f.match ?? '')} | ${mdEsc(f.message)}${f.excerpt ? ` _…${mdEsc(f.excerpt).slice(0, 140)}…_` : ''} | ${mdEsc(f.fix ?? '')} | ${isAccepted(f) ? 'protected text, kept on purpose' : isExpected(f) ? 'in change map' : ''} |\n`;
} else md += '_No findings._\n';
if (res.excluded.length) md += `\n## Passages the portal skips (analyst reports)\n\n${res.excluded.map((e) => `- ${mdEsc(e)}`).join('\n')}\n`;
if (res.notes.length) md += `\n## Notes\n\n${res.notes.map((n) => `- ${n}`).join('\n')}\n`;
md += `\nNot covered by rules (the portal's AI check looks at these): logos, colours other than blue/white, text inside images, sentences whose meaning changed, grammar.\n`;
fs.writeFileSync(mdFile, md);
console.log(`portal-check: ${verdict} (B${counts.BLOCKER} M${counts.MAJOR} R${counts.REVIEW} m${counts.MINOR}) → ${mdFile}`);
// Machine-readable verdict for gates.py (FINAL-PLAN §6): BLOCKER or MAJOR = the portal fails the file.
fs.writeFileSync(mdFile.replace(/\.md$/, '.json'), JSON.stringify({ verdict, counts, blocking: findings.filter((f) => ['BLOCKER', 'MAJOR'].includes(f.severity)).map((f) => ({ rule: f.rule, severity: f.severity, page: f.page, match: f.match ?? '', message: f.message, expected: isExpected(f), accepted: isAccepted(f) })) }, null, 1));
process.exitCode = counts.BLOCKER + counts.MAJOR ? 2 : 0;
