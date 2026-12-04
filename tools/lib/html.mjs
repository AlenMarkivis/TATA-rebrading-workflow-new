// Light HTML scanner for the job HTML (1–15 MB, mostly base64). No DOM library: it lists every start tag with its
// byte range, attributes, parent, matching close tag and page (<section class="page" data-page="N">), so tools can
// edit the file with exact string splices and never re-serialise it. Shared by recolor.mjs and fix-socials.mjs.
import fs from 'node:fs';
import path from 'node:path';

export const VOID = new Set(['area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr']);
const RAW = new Set(['script', 'style', 'textarea', 'title']);

export function scanHtml(html) {
  const tags = []; const stack = []; let i = 0; const n = html.length;
  while (i < n) {
    const lt = html.indexOf('<', i); if (lt < 0) break;
    if (html.startsWith('<!--', lt)) { const e = html.indexOf('-->', lt + 4); i = e < 0 ? n : e + 3; continue; }
    if (html[lt + 1] === '!' || html[lt + 1] === '?') { const e = html.indexOf('>', lt); i = e < 0 ? n : e + 1; continue; }
    if (html[lt + 1] === '/') {
      const m = /^<\/([a-zA-Z][\w:-]*)\s*>/.exec(html.slice(lt, lt + 80)); if (!m) { i = lt + 1; continue; }
      const name = m[1].toLowerCase(); const end = lt + m[0].length;
      const k = stack.map((t) => t.name).lastIndexOf(name);
      if (k >= 0) { while (stack.length > k) { const t = stack.pop(); t.close = t.name === name && stack.length === k ? [lt, end] : [lt, lt]; } }
      i = end; continue;
    }
    if (!/[a-zA-Z]/.test(html[lt + 1] || '')) { i = lt + 1; continue; }
    // start tag: quote-aware scan to the closing '>'
    let j = lt + 1; while (j < n && /[\w:-]/.test(html[j])) j++;
    const name = html.slice(lt + 1, j).toLowerCase(); let q = null;
    for (; j < n; j++) {
      const c = html[j];
      if (q) { const e = html.indexOf(q, j); j = e < 0 ? n : e; q = null; continue; }
      if (c === '"' || c === "'") q = c; else if (c === '>') break;
    }
    const end = j + 1; const selfClose = html[j - 1] === '/';
    const parent = stack.length ? stack[stack.length - 1].i : -1;
    const t = { i: tags.length, name, start: lt, end, attrStart: lt + 1 + name.length, attrEnd: selfClose ? j - 1 : j, selfClose, parent, close: null };
    const pm = name === 'section' && /data-page\s*=\s*"(\d+)"/.exec(html.slice(t.attrStart, Math.min(t.attrEnd, t.attrStart + 400)));
    t.page = pm ? +pm[1] : parent >= 0 ? tags[parent].page : 0;
    tags.push(t);
    if (RAW.has(name) && !selfClose) { const e = html.toLowerCase().indexOf(`</${name}`, end); const ce = e < 0 ? n : html.indexOf('>', e) + 1; t.close = [e < 0 ? n : e, ce]; t.inner = [end, e < 0 ? n : e]; i = ce; continue; }
    if (!VOID.has(name) && !selfClose) stack.push(t);
    i = end;
  }
  for (const t of stack) t.close = [n, n];
  return tags;
}

export const attrStr = (html, t) => html.slice(t.attrStart, t.attrEnd);
// One attribute value ({ value, start, end } in file offsets) or null.
export function getAttr(html, t, name) {
  const s = attrStr(html, t); const re = new RegExp(`(^|[\\s"'])(${name})\\s*=\\s*("([^"]*)"|'([^']*)'|([^\\s>]+))`, 'i'); const m = re.exec(s);
  if (!m) return null;
  const v = m[4] ?? m[5] ?? m[6] ?? ''; const absEnd = t.attrStart + m.index + m[0].length;
  const off = absEnd - v.length - (m[6] != null ? 0 : 1);
  return { value: v, start: off, end: off + v.length };
}
// "data:image/png;base64,…" collapsed for display
export const shortSrc = (s) => String(s || '').replace(/data:[a-z]+\/[a-z0-9.+-]+;base64,[A-Za-z0-9+/=]+/g, (m) => `data:…(${Math.round(m.length * 0.75 / 1024)}kB)`);
export function describe(html, t) {
  const cls = getAttr(html, t, 'class')?.value; const line = getAttr(html, t, 'data-line')?.value; const alt = getAttr(html, t, 'alt')?.value;
  return `${t.name}${cls ? '.' + cls.trim().split(/\s+/).join('.') : ''}${line ? `[${line}]` : ''}${alt ? `[alt="${alt}"]` : ''}`;
}

// Logos are never changed (CLAUDE.md decisions). A logo is marked by: class/id containing "logo", a data-logo attribute,
// data-art="keep" (auto-build "keep" artwork), or an <img>/<image> alt that names a brand (short, not a description).
const DESC = /map|diagram|chart|graph|photo|picture|image|icon|figure|illustration|screenshot|background|texture|banner|art\b|arrow|pattern/i;
export function isLogoTag(html, t) {
  const a = attrStr(html, t).replace(/data:[^"')\s]+/g, '');
  if (t.name === 'filter' || t.name === 'mask' || t.name === 'clippath') return false; // defs, not drawn
  if (/\b(class|id)\s*=\s*["'][^"']*logo/i.test(a) || /\bdata-logo\b/i.test(a) || /\bdata-art\s*=\s*["']keep/i.test(a) || /url\(#[^)]*logo/i.test(a)) return true;
  const alt = /\balt\s*=\s*["']([^"']*)["']/i.exec(a)?.[1]?.trim();
  if (alt && /logo/i.test(alt)) return true;
  if (alt && (t.name === 'img' || t.name === 'image') && alt.split(/\s+/).length <= 4 && !DESC.test(alt)) return true;
  return false;
}
export function inLogo(html, tags, t) { for (let x = t; x; x = x.parent >= 0 ? tags[x.parent] : null) if (isLogoTag(html, x)) return x; return null; }

// Positioned box of a tag from its inline style (left/top/width/height in pt), or null.
export function styleBox(html, t) {
  const st = getAttr(html, t, 'style')?.value || ''; const g = (k) => { const m = new RegExp(`(?:^|;)\\s*${k}\\s*:\\s*(-?[\\d.]+)pt`, 'i').exec(st); return m ? +m[1] : null; };
  const x = g('left'), y = g('top'), w = g('width'), h = g('height');
  return x == null || y == null ? null : { x, y, w: w ?? 0, h: h ?? 0 };
}

// Map DOM elements (document.querySelectorAll('*') order, as Chrome parsed it) to scanner tags. Chrome adds implied
// html/head/body/tbody elements; anything else that does not line up throws, so callers fall back safely.
export function alignDom(domNames, tags) {
  const map = new Array(domNames.length).fill(-1); let k = 0;
  for (let d = 0; d < domNames.length; d++) {
    const nm = domNames[d];
    if (k < tags.length && tags[k].name === nm) { map[d] = k++; continue; }
    if (['html', 'head', 'body', 'tbody'].includes(nm)) continue;
    throw new Error(`HTML structure does not line up with Chrome's DOM at element ${d} <${nm}> (scanner has <${tags[k]?.name}>)`);
  }
  return map;
}

// Next free backup name: <name>.vN.html (looks at existing .vN.html and .vN-label.html files).
export function backupHtml(file) {
  const dir = path.dirname(file), base = path.basename(file, '.html');
  let n = 0; for (const f of fs.readdirSync(dir)) { const m = f.match(new RegExp(`^${base.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\.v(\\d+)(?:[-.][^/]*)?\\.html$`)); if (m) n = Math.max(n, +m[1]); }
  const out = path.join(dir, `${base}.v${n + 1}.html`); fs.copyFileSync(file, out); return out;
}

// Apply non-overlapping splices [{start,end,text}] to a string.
export function splice(html, edits) {
  edits.sort((a, b) => b.start - a.start); let s = html;
  for (const e of edits) s = s.slice(0, e.start) + e.text + s.slice(e.end);
  return s;
}
