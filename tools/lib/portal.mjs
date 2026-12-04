// Loads the portal's own QC rulebook (`automated checks/qcRules.ts` + `nameMap.data.ts`) so we run
// exactly the checks the portal runs. The .ts files are copied to tools/portal/ with their import
// paths fixed ('./x' → './x.ts'); Node 24 runs them directly (type stripping). The copy is refreshed
// whenever a file in `automated checks/` is newer, so updating that folder is all that is needed.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { ROOT } from './common.mjs';

const SRC = path.join(ROOT, 'automated checks');
const DST = path.join(ROOT, 'tools/portal');
const FILES = ['qcRules.ts', 'nameMap.data.ts', 'fileCheck.ts'];

function refresh() {
  if (!fs.existsSync(SRC)) {
    if (fs.existsSync(path.join(DST, 'qcRules.ts'))) return; // use the last copy
    throw new Error(`Portal rulebook not found: ${SRC}`);
  }
  fs.mkdirSync(DST, { recursive: true });
  const pkg = path.join(DST, 'package.json'); // the .ts files are ES modules
  if (!fs.existsSync(pkg)) fs.writeFileSync(pkg, '{ "type": "module" }\n');
  for (const f of FILES) {
    const from = path.join(SRC, f);
    const to = path.join(DST, f);
    if (!fs.existsSync(from)) continue;
    if (fs.existsSync(to) && fs.statSync(to).mtimeMs >= fs.statSync(from).mtimeMs) continue;
    const code = fs.readFileSync(from, 'utf8').replace(/from '\.\/(qcRules|nameMap\.data|fileCheck)'/g, "from './$1.ts'");
    fs.writeFileSync(to, code);
  }
}

let cached;
/** { rules: qcRules.ts exports, names: nameMap.data.ts exports } */
export async function loadPortal() {
  if (cached) return cached;
  refresh();
  // Node prints an "ExperimentalWarning" for type stripping on some versions: not useful here.
  const emit = process.emitWarning;
  process.emitWarning = (w, ...a) => (String(w).includes('Type Stripping') || String(a[0]).includes('ExperimentalWarning') ? undefined : emit.call(process, w, ...a));
  const rules = await import(pathToFileURL(path.join(DST, 'qcRules.ts')).href);
  const names = await import(pathToFileURL(path.join(DST, 'nameMap.data.ts')).href);
  process.emitWarning = emit;
  cached = { rules, names };
  return cached;
}

/** extract.json pages → the portal's PageText[]: one line per text line, end-of-line hyphens joined. */
export function portalPages(extract) {
  return extract.pages.map((p) => {
    let s = '';
    for (const l of p.lines) {
      if (/[A-Za-z]-$/.test(s) && /^[a-z]/.test(l.text)) s += l.text;
      else s += (s ? '\n' : '') + l.text;
    }
    return { page: p.page, text: s };
  });
}

// Deliberately narrow: only capitals, spacing/hyphens, ™/® and a word-final "s" may differ, so
// distinct products ("Cloud IaaS" / "Cloud PaaS") can never be matched to each other.
const loose = (s) => s.toLowerCase().replace(/[™®]/g, '').split(/[\s-]+/).filter(Boolean).map((w) => w.replace(/s$/, '')).join('');

/**
 * The portal's spelling of a name when ours differs only by capitals, spacing or a missing/extra
 * final "s" ("Tata Communication Managed Hosting" → "Tata Communications Managed Hosting",
 * "Whatsapp" → "WhatsApp"). Null when the portal has no such name or the spelling is the same.
 */
export function portalSpelling(name, portalNames) {
  if (!name || portalNames.includes(name)) return null;
  const s = loose(name);
  const hit = portalNames.find((p) => loose(p) === s);
  return hit && hit !== name ? hit : null;
}
