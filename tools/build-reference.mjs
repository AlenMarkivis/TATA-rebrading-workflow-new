#!/usr/bin/env node
// Builds the compiled name lookup from the two workbooks. Run once, and again whenever a workbook changes.
// Usage: node tools/build-reference.mjs
// Writes: reference/name-map.json  (machine)  and  reference/NAME-MAP.md (compact, what Claude reads)
import fs from 'node:fs';
import path from 'node:path';
import ExcelJS from 'exceljs';

import { fileURLToPath } from 'node:url';
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PORT = path.join(ROOT, 'reference/sheets/portfolio-rearchitecture.xlsx');
const NOMEN = path.join(ROOT, 'reference/sheets/nomenclature-guidance.xlsx');

const cellText = (c) => {
  if (c == null) return '';
  if (typeof c === 'object') {
    if (c.richText) return c.richText.map((t) => t.text).join('');
    if (c instanceof Date) return c.toISOString().slice(0, 10);
    return String(c.text ?? c.result ?? c.hyperlink ?? '');
  }
  return String(c);
};
const clean = (s) => s.replace(/\s+/g, ' ').trim();
async function rows(file) {
  const wb = new ExcelJS.Workbook(); await wb.xlsx.readFile(file);
  const out = [];
  wb.eachSheet((ws) => ws.eachRow((r, i) => out.push({ sheet: ws.name.trim(), row: i, cells: r.values.slice(1).map((c) => clean(cellText(c))) })));
  return out;
}

// ---- Nomenclature "All Products": the client-approved spelling of every product name
const nomRows = await rows(NOMEN);
const approvedNames = nomRows.filter((r) => r.sheet === 'All Products' && r.row > 1 && r.cells[1])
  .map((r) => ({ portfolio: r.cells[0], name: r.cells[1], refs: r.cells.slice(2, 7).filter(Boolean), ref: `Nomenclature!All Products!R${r.row}` }));
const approvedSet = new Set(approvedNames.map((n) => n.name.toLowerCase()));

// ---- Portfolio rearchitecture: old → proposed, with status. Header rows are re-detected inside each sheet
// because some sheets contain several sub-tables.
const portRows = await rows(PORT);
const mappings = []; let hdr = null; let lastSheet = '';
for (const r of portRows) {
  if (r.sheet !== lastSheet) { hdr = null; lastSheet = r.sheet; }
  const low = r.cells.map((c) => c.toLowerCase());
  const oldI = low.findIndex((c) => /^(existing|old) (product )?names?$|^existing product names$|^product name$/.test(c));
  const newI = low.findIndex((c) => /^(proposed|recommended) (product )?name$/.test(c));
  if (oldI >= 0 && newI >= 0) {
    hdr = { oldI, newI, statusI: low.findIndex((c) => c === 'status'), feedbackI: low.findIndex((c) => /feedback/.test(c)) };
    continue;
  }
  if (!hdr) continue;
  const oldName = r.cells[hdr.oldI] || ''; const proposed = r.cells[hdr.newI] || '';
  if (!oldName && !proposed) continue;
  if (r.cells.filter(Boolean).length === 1 && /OFFERINGS$/.test(r.cells.find(Boolean))) continue;
  const statusRaw = [hdr.statusI, hdr.feedbackI].filter((i) => i >= 0).map((i) => r.cells[i]).filter(Boolean).join(' / ');
  const sheetApproved = /^approved\b/i.test(statusRaw) || /(^|\/ )approved\b/i.test(statusRaw);
  // proposed cell may hold options separated by " / "; the client file decides which is exact
  const proposedOptions = proposed.split(/\s+\/\s+|\n/).map(clean).filter(Boolean);
  const exactClient = proposedOptions.find((p) => approvedSet.has(p.toLowerCase()));
  // Simple rule: in the client file = CHANGE, unless the sheet explicitly says to hold it.
  const hold = /awaiting|pending|retain|tbd|not approved|on hold|reject/i.test(statusRaw);
  let status, why;
  if ((!proposed || /^no change/i.test(proposed)) && !hold) { status = 'KEEP'; why = 'current name stays (no rename in sheet)'; }
  else if (!proposed || /^not applicable|^n\/?a$|^delete|^retire|^no change|^not required/i.test(proposed)) { status = 'FLAG'; why = proposed ? `sheet says: ${proposed.slice(0, 60)}` : `no replacement; sheet says: ${statusRaw}`; }
  else if (!exactClient) { status = 'FLAG'; why = 'proposed name not in client file'; }
  else if (hold) { status = 'FLAG'; why = `sheet says: ${statusRaw}`; }
  else { status = 'CHANGE'; why = sheetApproved ? 'approved in sheet + client file' : 'in client file'; }
  void sheetApproved;
  mappings.push({
    old: oldName,
    // sources drop the "for": "GlobalRapide Microsoft Teams Rooms" is R35, not bare GlobalRapide (user 2026-12-10: the sheet wins)
    aliases: [...new Set([oldName, ...oldName.split(/\s*\/\s*|\n|,\s(?=[A-Z])/).map(clean)].flatMap((a) => /^(GlobalRapide|Kaleyra) for /.test(a) ? [a, a.replace(' for ', ' ')] : [a]))].filter((a) => a.length >= 3),
    proposed, clientName: exactClient || null, status, why, statusRaw, ref: `Portfolio!${r.sheet}!R${r.row}`,
  });
}

// ---- Fixed lists used by the scanner
const legacyBrands = ['IZO', 'IZO™', 'IZO™+', 'izo', 'Vayu', 'Kaleyra', 'Kalerya', 'Commotion', 'InstaCC', 'GlobalRapide', 'JAMVEE', 'Jamvee', 'MOVE™', 'NetFoundry?'];
const categoryTerms = ['SD-WAN', 'SDWAN', 'SASE', 'WAN', 'NaaS', 'CPaaS', 'CCaaS', 'UCaaS', 'SMS', 'RCS', 'IoT', 'LoRaWAN', 'Kubernetes', 'SaaS', 'IaaS', 'PaaS', 'API', 'APIs', 'Voice AI', 'AI Workers', 'AI Cloud', 'Cloud', 'MPLS', 'DIA', 'VPN', 'ZTNA', 'NGFW', 'SSE', 'CDN', 'DDoS', 'MDR', 'GPUaaS', 'DRaaS', 'DBaaS', 'Contact centre platform'];

// ---- Portal name map (automated checks/nameMap.data.ts): the client portal fails a file whose name
// spelling differs from it. Where the sheet has a typo the portal corrects (capitals, spacing, a
// missing final "s"), use the portal spelling (user decision 2026-11-26). Other disagreements are listed.
const { loadPortal, portalSpelling } = await import('./lib/portal.mjs');
const { names: portal } = await loadPortal();
const portalApproved = [...new Set([...portal.APPROVED_NAMES.map((n) => n.approved).filter(Boolean), ...portal.PORTFOLIO_NAMES.map((p) => p.name)])];
const spellingFixes = [];
for (const n of approvedNames) {
  const fix = portalSpelling(n.name, portalApproved);
  if (fix) {
    spellingFixes.push({ from: n.name, to: fix, ref: n.ref }); n.sheetName = n.name; n.name = fix;
    // The descriptive references repeat the product part with the same typo.
    const part = (s) => s.replace(/^Tata Communications? /, '');
    if (part(n.sheetName) !== part(fix)) n.refs = n.refs.map((r) => r.split(part(n.sheetName)).join(part(fix)));
  }
}
// Descriptive references the portal's rules would flag ("our Managed Managed Hosting Service"): mark them.
const { rules: portalRules } = await loadPortal();
for (const n of approvedNames) {
  n.refs = n.refs.map((r) => {
    const hits = portalRules.scanPage({ page: 1, text: r }).filter((h) => h.kind !== 'legacy');
    return hits.length ? `${r} ⚠ portal ${hits.map((h) => h.rule).join(',')}: do not use` : r;
  });
}
for (const m of mappings) {
  const fix = portalSpelling(m.clientName || m.proposed, portalApproved);
  if (!fix) continue;
  if (m.clientName) { m.sheetName = m.clientName; m.clientName = fix; } else { m.sheetName = m.proposed; m.proposed = fix; }
  m.why += ' · spelling per portal';
  if (!spellingFixes.some((f) => f.from === m.sheetName)) spellingFixes.push({ from: m.sheetName, to: fix, ref: m.ref });
}
const portalSet = new Set(portalApproved);
const notInPortal = mappings.filter((m) => m.status === 'CHANGE' && !portalSet.has(m.clientName));

const data = { builtAt: new Date().toISOString(), portalNameMap: portal.NAME_MAP_VERSION, approvedNames, mappings, spellingFixes, notInPortal: notInPortal.map((m) => ({ old: m.old, name: m.clientName, ref: m.ref })), legacyBrands: legacyBrands.filter((b) => !b.endsWith('?')), categoryTerms };
fs.writeFileSync(path.join(ROOT, 'reference/name-map.json'), JSON.stringify(data, null, 1));

// ---- Compact markdown for Claude (this is the ONLY nomenclature file passes need to read)
const esc = (s) => (s || '').replace(/\|/g, '\\|');
let md = `# Name map (generated — do not edit; run \`node tools/build-reference.mjs\`)\n\nBuilt ${data.builtAt.slice(0, 16)} from \`reference/sheets/\`.\n\n`;
md += `## Status\n\n- **CHANGE**: the new name is in the client file. Rename to the exact spelling shown.\n- **KEEP**: the current name is already correct. Leave it, no question needed.\n- **FLAG**: the sheet says to hold it (awaiting, retain, TBD, end-of-life), or the new name is not in the client file. Leave it unchanged and list it as a question.\n\n`;
md += `## Old name → new name (${mappings.length} rows)\n\n| Old name (as in sheet) | New name (client-exact) | Status | Why | Source |\n|---|---|---|---|---|\n`;
for (const m of mappings) md += `| ${esc(m.old)} | ${esc(m.clientName || m.proposed)} | ${m.status} | ${esc(m.why).slice(0, 80)} | ${m.ref} |\n`;
md += `\n## Client-approved product names (exact spelling) and descriptive references\n\nUse a descriptive reference only after the full name has been introduced.\n\n| Approved name | Descriptive references | Source |\n|---|---|---|\n`;
for (const n of approvedNames) md += `| ${esc(n.name)} | ${esc(n.refs.join('; '))} | ${n.ref} |\n`;
md += `\n## Spelling taken from the portal name map (${portal.NAME_MAP_VERSION})\n\nThe sheet spelling has a typo the portal would fail. The tables above already use the portal spelling.\n\n| Sheet spelling | Portal spelling (use this) | Source |\n|---|---|---|\n`;
for (const f of spellingFixes) md += `| ${esc(f.from)} | ${esc(f.to)} | ${f.ref} |\n`;
if (!spellingFixes.length) md += `| _none_ | | |\n`;
md += `\n## CHANGE names the portal does not list\n\nThe portal does not know these names: it may not flag them, but cannot confirm them either. Use them as above; mention them in the job's TRACKER-NOTES if one is used.\n\n`;
md += notInPortal.length ? notInPortal.map((m) => `- ${esc(m.old)} → ${esc(m.clientName)} (${m.ref})`).join('\n') + '\n' : '_none_\n';
md += `\n## Legacy brand tokens (must not survive unless a rule protects them)\n\n${data.legacyBrands.join(', ')}\n\n## Category terms (never add the brand in front of these)\n\n${categoryTerms.join(', ')}\n`;
fs.writeFileSync(path.join(ROOT, 'reference/NAME-MAP.md'), md);

const counts = mappings.reduce((a, m) => ((a[m.status] = (a[m.status] || 0) + 1), a), {});
console.log(`OK: ${approvedNames.length} client names, ${mappings.length} mappings`, counts);
