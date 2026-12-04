#!/usr/bin/env node
// Seeds the change map. Finds legacy names, approved names, category terms, third-party/protected
// candidates, numbers, quotes, legal text and UK-spelling candidates in an extract.json.
// Usage: node tools/scan.mjs <extract.json> <out.md>
// Output is CANDIDATES ONLY. Claude decides each row in approved-change-map.md.
import fs from 'node:fs';
import { nameMap, readJSON, mdEsc } from './lib/common.mjs';
import { numbers } from './lib/pdf.mjs';

const [src, out] = process.argv.slice(2);
if (!src || !out) { console.error('Usage: scan.mjs <extract.json> <out.md>'); process.exit(1); }
const ex = readJSON(src); const nm = nameMap();

const THIRD_PARTY = ['AWS', 'Amazon', 'Microsoft', 'Azure', 'Teams', 'Google', 'GCP', 'Oracle', 'OCI', 'IBM', 'Salesforce', 'SAP', 'Zoom', 'Webex', 'Cisco', 'Genesys', 'NiCE', 'Zscaler', 'Palo Alto', 'Fortinet', 'Netskope', 'Versa', 'VMware', 'Cloudflare', 'Akamai', 'Equinix', 'Megaport', 'NetFoundry', 'Nokia', 'Ericsson', 'Juniper', 'Aruba', 'HPE', 'Dell', 'Nvidia', 'NVIDIA', 'Intel', 'WhatsApp', 'Whatsapp', 'Meta', 'Apple', 'Android', 'TCS', 'Tata Consultancy', 'Tata Sons', 'Gartner', 'IDC', 'ISG', 'Frost', 'Avasant', 'Omdia', 'Forrester', 'Defense News', 'HIPAA', 'GDPR', 'ISO', 'Formula'];
const UK = [['center', 'centre'], ['centers', 'centres'], ['Center', 'Centre'], ['organization', 'organisation'], ['organizations', 'organisations'], ['optimize', 'optimise'], ['optimized', 'optimised'], ['optimization', 'optimisation'], ['color', 'colour'], ['fiber', 'fibre'], ['fueled', 'fuelled'], ['signaling', 'signalling'], ['analyze', 'analyse'], ['program ', 'programme '], ['enroll', 'enrol'], ['modeling', 'modelling'], ['labeled', 'labelled'], ['prioritize', 'prioritise'], ['utilize', 'utilise'], ['realize', 'realise'], ['minimize', 'minimise'], ['maximize', 'maximise'], ['customize', 'customise'], ['standardize', 'standardise'], ['defense', 'defence'], ['license ', 'licence '], ['catalog ', 'catalogue '], ['labor', 'labour'], ['behavior', 'behaviour'], ['favor', 'favour'], ['traveling', 'travelling'], ['canceled', 'cancelled'], ['gray', 'grey'], ['aluminum', 'aluminium']];
const IZE_OK = /^(size|sizes|sized|prize|prizes|seize|seized|seizing|capsize|baize|maize|citizen|citizens|organize?d?$)/i; // words that are -ize in UK English too (organize handled by the list)

const rows = { legacy: [], approved: [], category: [], third: [], numbers: [], quotes: [], legal: [], uk: [], hyphen: [], caps: [] };
const reEsc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const mapAliases = nm.mappings.flatMap((m) => m.aliases.map((a) => ({ a, m }))).filter(({ a }) => a.length >= 4).sort((x, y) => y.a.length - x.a.length);

for (const pg of ex.pages) pg.lines.forEach((l, i) => {
  const id = `P${pg.page}.L${i + 1}`; const t = l.text; const loc = `${id} (${l.size}pt)`;
  for (const b of nm.legacyBrands) if (new RegExp(`(^|[^A-Za-z])${reEsc(b)}(?![a-z])`).test(t)) rows.legacy.push([loc, b, t]);
  const seen = new Set();
  for (const { a, m } of mapAliases) if (!seen.has(m) && new RegExp(`(^|\\W)${reEsc(a)}(\\W|$)`, 'i').test(t)) { seen.add(m); rows.legacy.push([loc, `${a} → ${m.clientName || m.proposed} [${m.status}] ${m.ref}`, t]); }
  for (const n of nm.approvedNames) if (t.toLowerCase().includes(n.name.toLowerCase())) rows.approved.push([loc, n.name, t]);
  if (/Tata Communications\s+[A-Z]/.test(t)) rows.approved.push([loc, '"Tata Communications <Capitalised>" — check against client list', t]);
  const tNoNames = nm.approvedNames.reduce((s, n) => s.split(n.name).join(' '), t);
  for (const c of nm.categoryTerms) if (new RegExp(`(^|\\W)${reEsc(c)}(\\W|$)`).test(tNoNames)) rows.category.push([loc, c, t]);
  for (const c of THIRD_PARTY) if (new RegExp(`(^|\\W)${reEsc(c)}(\\W|$)`).test(t)) rows.third.push([loc, c, t]);
  const nums = numbers(t); if (nums.length) rows.numbers.push([loc, nums.join('  '), t]);
  if (/["“”]|’[^s]/.test(t)) rows.quotes.push([loc, 'quote marks', t]);
  if (/©|copyright|all rights reserved|trademark|registered|disclaimer|confidential/i.test(t)) rows.legal.push([loc, 'legal', t]);
  for (const [us, uk] of UK) if (new RegExp(`\\b${reEsc(us.trim())}\\b`, 'i').test(t)) rows.uk.push([loc, `${us.trim()} → ${uk.trim()}`, t]);
  // general -ize / -yze forms (modernizing, digitized, analyzed…) not in the list above
  for (const w of t.match(/\b[A-Za-z]+(?:iz|yz)(?:e|es|ed|ing|ation|ations|er|ers)\b/g) || []) {
    if (IZE_OK.test(w) || UK.some(([us]) => us.trim().toLowerCase() === w.toLowerCase())) continue;
    rows.uk.push([loc, `${w} → ${w.replace(/iz(?=e|ing|ation|er)/, 'is').replace(/yz/, 'ys')} (check)`, t]);
  }
  const hy = t.match(/\b\w+ly-\w+/g); if (hy) rows.hyphen.push([loc, hy.join(', '), t]);
  if (t.length > 12 && t === t.toUpperCase() && /[A-Z]{4}/.test(t)) rows.caps.push([loc, 'ALL CAPS (design choice? flag, do not change)', t]);
});

const sec = (title, note, list, cols = ['Line', 'Hit', 'Text']) => `\n## ${title} (${list.length})\n\n${note}\n\n` + (list.length ? `| ${cols.join(' | ')} |\n|${cols.map(() => '---').join('|')}|\n` + list.map((r) => `| ${r.map(mdEsc).join(' | ')} |`).join('\n') + '\n' : '_none_\n');
let md = `# Scan candidates — ${ex.file.split(/[\\/]/).pop()}\n\nAUTOMATED CANDIDATES ONLY. Every hit needs a human/Claude decision in approved-change-map.md. Missing hits are possible: also read text.md and look at every page image.\n`;
md += sec('Legacy / old product names', 'Check each one against NAME-MAP.md. Only CHANGE rows may be renamed.', rows.legacy);
md += sec('Already-approved names present', 'Check the exact spelling and first-mention rule.', rows.approved);
md += sec('Category terms', 'Never brand these.', rows.category);
md += sec('Third-party / customer / protected candidates', 'Preserve exactly.', rows.third);
md += sec('Numbers and figures', 'Preserve exactly. The QC passes compare these automatically.', rows.numbers);
md += sec('Quotations', 'Preserve exactly, including typos inside quotes.', rows.quotes);
md += sec('Legal / copyright', 'Preserve. If out of date, flag it and do not edit.', rows.legal);
md += sec('UK spelling candidates', 'Change only outside quotes, proper names and titles. Log every change.', rows.uk);
md += sec('-ly hyphenation candidates', 'Example: "fully-integrated" → "fully integrated".', rows.hyphen);
md += sec('All-caps lines', 'Flag them. Do not change them.', rows.caps);
md += `\n## Pages with no extractable text\n\n${ex.pages.filter((p) => !p.lines.length).map((p) => `- Page ${p.page}: image-only → transcribe manually and verify against the page image`).join('\n') || '_none_'}\n`;
md += `\n## Large images (may contain baked-in text → inspect visually)\n\n${ex.pages.flatMap((p) => p.images.filter((im) => im.w * im.h > 0.05 * p.widthPt * p.heightPt).map((im) => `- p${p.page} ${im.id} ${Math.round(im.w)}×${Math.round(im.h)}pt`)).join('\n') || '_none_'}\n`;
fs.writeFileSync(out, md);
console.log(`scan: legacy ${rows.legacy.length}, approved ${rows.approved.length}, category ${rows.category.length}, third-party ${rows.third.length}, numbers ${rows.numbers.length}, UK ${rows.uk.length} → ${out}`);
