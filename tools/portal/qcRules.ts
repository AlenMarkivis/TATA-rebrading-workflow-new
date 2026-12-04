// The nomenclature and language rulebook (docs/qc-rules, I105), as far as rules can check it
// without judgement: legacy sub-brand names, banned abbreviations, the exact form of approved
// names, the marks a find-and-replace leaves behind, UK English and copy hygiene, and what a
// comparison with the original shows. Design files are collateral (R-5.24): sections 3, 4, 6, 7
// and 8 apply, the web-page section rules (section 5) do not. Pure functions over page text.
//
// What stays with people (or the AI check, once it is on): whether a sentence still means the
// same (R-6.1), grammar that needs reading, colours (R-9.1) and text inside images (R-9.3).
import type { FileFinding, FindingOrigin, PageText, QcSeverity } from './fileCheck.ts';
import {
  APPROVED_NAMES,
  LEGACY_TOKENS,
  NO_REPLACEMENT_NAMES,
  PARTNER_NAMES,
  PORTFOLIO_NAMES,
} from './nameMap.data.ts';

export { LEGACY_TOKENS, NAME_MAP_VERSION } from './nameMap.data.ts';
export const RULEBOOK_VERSION = '1.1, 21 November 2026';

export const OWNERSHIPS = ['OWNED', 'THIRD-PARTY', 'MIXED', 'UNCERTAIN'] as const;
export type Ownership = (typeof OWNERSHIPS)[number];

export const QC_VERDICTS = [
  'PASS',
  'PASS WITH CORRECTIONS',
  'FAIL',
  'HOLD FOR REVIEW',
  'NOT CHECKED (THIRD-PARTY)',
] as const;
export type QcVerdict = (typeof QC_VERDICTS)[number];

export type Confidence = 'HIGH' | 'MEDIUM' | 'LOW';

/** One place in the text where a rule is breached. */
export interface RuleHit {
  rule: string;
  severity: QcSeverity;
  page: number;
  /** Where on the page (for ordering). */
  index: number;
  /** The exact text found. */
  match: string;
  /** What groups repeated hits: the legacy name, the misspelt word. */
  key: string;
  /** What is compared with the original: the sub-brand for a legacy name, else the key. */
  originKey: string;
  issue: string;
  fix?: string;
  excerpt: string;
  confidence: Confidence;
  kind: 'legacy' | 'remove' | 'form' | 'sentence' | 'spelling' | 'hygiene';
  /** For a legacy name: what replaces it, and how settled that name is. */
  approved?: string | null;
  status?: string;
}

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const L = '[\\p{L}\\p{N}]';
const NOT_BEFORE = `(?<!${L})`;
const NOT_AFTER = `(?!${L})`;
const collapse = (s: string) => s.replace(/\s+/g, ' ').trim();
const BRAND = 'Tata Communications';

/** The text around a find, cut at whole words. */
function excerptAt(text: string, index: number, length: number): string {
  let from = Math.max(0, index - 80);
  let to = Math.min(text.length, index + length + 80);
  if (from > 0) {
    const space = text.slice(from, index).search(/\s/);
    if (space >= 0) from += space + 1;
  }
  if (to < text.length) {
    const tail = text.slice(index + length, to);
    const space = tail.search(/\s\S*$/);
    if (space >= 0) to = index + length + space;
  }
  return `${from > 0 ? '…' : ''}${collapse(text.slice(from, to))}${to < text.length ? '…' : ''}`;
}

/** How settled a name is, in words: nothing for an approved name. */
export function nameStatusWords(status: string | null | undefined): string {
  switch (status) {
    case undefined:
    case null:
    case '':
    case 'Approved':
    case 'No change':
      return '';
    case 'Proposed':
      return 'proposed name';
    case 'Awaiting approval':
      return 'name awaiting approval';
    case 'Interim':
      return 'interim name';
    default:
      return 'name not final';
  }
}

// ---------------------------------------------------------------- the name map as patterns

/** A name as a loose pattern: any spacing or hyphen between words, marks optional. */
function loosePattern(name: string, join = SEP): string {
  return name
    .replace(/(\S)[-\u2010-\u2015]\s+/g, '$1 ')
    .replace(/\s+[-\u2010-\u2015](\S)/g, ' $1')
    .split(/\s+/)
    .filter((word) => !/^[-\u2010-\u2015]$/.test(word))
    .map((word) =>
      escapeRe(word)
        .replace(/™/g, '™?')
        .replace(/®/g, '®?')
        .replace(/\\\+/g, '\\+?')
        .replace(/&/g, '(?:&|and)')
        .replace(/[-\u2010-\u2015]/g, `${HYPHEN}?`),
    )
    .join(join);
}
const HYPHEN = '[-\\u2010-\\u2015\\s]';
const SEP = '[\\s\\u2010-\\u2015-]+';
const RUN = '[\\s\\u2010-\\u2015-]*';

interface TokenBase {
  /** The token as the name map writes it. */
  token: string;
  re: RegExp;
  rule: string;
  severity: QcSeverity;
  /** Names that start with this token, longest first: the legacy products and the "also match". */
  names: { re: RegExp; legacy: string; approved?: string | null; status?: string; note?: string }[];
}

const startsWith = (name: string, token: string, caseSensitive: boolean) =>
  caseSensitive ? name.startsWith(token) : name.toLowerCase().startsWith(token.toLowerCase());

function buildTokens(): TokenBase[] {
  const bases: TokenBase[] = [];
  for (const row of LEGACY_TOKENS) {
    const rule =
      row.token === 'MCC' || row.token === 'MCN'
        ? 'R-3.2'
        : row.token === 'formerly known as'
          ? 'R-2.6'
          : 'R-3.1';
    // "Also match" forms that do not begin with the token are tokens of their own
    // ("Media Enabled Services", "previously known as"); a bracketed form is the token itself.
    const own = [row.token, ...row.also.filter((a) => !startsWith(a, row.token, false))].filter(
      (t) => !/^\(.*\)$/.test(t) && !t.startsWith(`${BRAND} `),
    );
    for (const token of own) {
      const flags = row.caseSensitive ? 'gu' : 'giu';
      const names: TokenBase['names'] = [];
      for (const a of row.also) {
        if (a !== token && startsWith(a, token, row.caseSensitive)) names.push(nameEntry(a));
      }
      for (const n of APPROVED_NAMES) {
        for (const legacy of n.legacy) {
          if (!startsWith(legacy.replace(/[™®+]/g, ''), token, row.caseSensitive)) continue;
          names.push({
            ...nameEntry(legacy),
            approved: n.approved,
            status: n.status,
            ...(n.note ? { note: n.note } : {}),
          });
        }
      }
      // Longest first, and a name with a replacement before the same name without one.
      names.sort(
        (a, b) =>
          b.legacy.length - a.legacy.length ||
          Number(b.approved !== undefined) - Number(a.approved !== undefined),
      );
      bases.push({
        token,
        re: new RegExp(`${NOT_BEFORE}${loosePattern(token)}[™®]?\\+?${NOT_AFTER}`, flags),
        rule,
        severity: row.severity,
        names,
      });
    }
  }
  return bases;
}
const nameEntry = (legacy: string) => ({
  re: new RegExp(`${loosePattern(legacy)}${NOT_AFTER}`, 'iuy'),
  legacy,
});

const TOKENS = buildTokens();

/** How a bare token is replaced when the name map has no one-to-one name for it. */
const BARE_FIX =
  'Remove the sub-brand: use the approved product name from the name map, or a descriptive reference such as “our … solution” where the full name does not fit.';

// ---------------------------------------------------------------- passages left unchecked

const ANALYST_FORMATS = [
  'IDC MarketScape',
  'IDC Spotlight',
  'IDC InfoBrief',
  'Magic Quadrant',
  'Critical Capabilities',
  'Gartner Market Guide',
  'Gartner Peer Insights',
  'Forrester Wave',
  'Total Economic Impact',
  'Omdia Universe',
  'Frost Radar',
  'PEAK Matrix',
  'ISG Provider Lens',
  'RadarView',
  'GigaOm Radar',
  'HFS Horizons',
];
const PUBLISHERS = [
  'IDC',
  'Gartner',
  'Forrester',
  'Omdia',
  'Frost & Sullivan',
  'Everest Group',
  'ISG',
  'Avasant',
  'GigaOm',
  'HFS Research',
  'GlobalData',
  'Analysys Mason',
  'Juniper Research',
  'Kaleido Intelligence',
  'ROCCO',
  'Zinnov',
  'Information Services Group',
  'TechTarget',
  'Enterprise Strategy Group',
  'S&P Global',
  '451 Research',
  'Futurum',
  'KuppingerCole',
  'NelsonHall',
  'Quadrant Knowledge Solutions',
  'Harvard Business Review',
  'MIT Technology Review',
  'Economist Impact',
];
const alt = (list: readonly string[]) =>
  list.map((s) => escapeRe(s).replace(/ /g, '\\s+')).join('|');
const FORMAT_RE = new RegExp(`(?:${alt(ANALYST_FORMATS)})`, 'giu');
/** How far back a sentence naming a report is looked for its start. */
const MAX_SENTENCE_BACK = 300;
const QUOTE_RE = /“[^“”]{12,700}”|"[^"\n]{12,700}"/gu;

interface Span {
  from: number;
  to: number;
  why: 'quote' | 'report';
}

/** Direct quotations and sentences naming a third-party report: not ours to correct (R-2.4). */
function excludedSpans(text: string): Span[] {
  const spans: Span[] = [];
  for (const m of text.matchAll(QUOTE_RE)) {
    spans.push({ from: m.index, to: m.index + m[0].length, why: 'quote' });
  }
  for (const m of text.matchAll(FORMAT_RE)) {
    // The sentence around the report's name: its title is kept exactly as published. A sentence
    // ends at a full stop followed by a space or a line break; a line that only wraps does not
    // end it. Never more than a few lines back, so one name cannot excuse a whole page.
    const before = text.slice(Math.max(0, m.index - MAX_SENTENCE_BACK), m.index);
    let start = 0;
    for (const end of before.matchAll(/[.!?]["”’)]?\s|\n\s*\n/gu))
      start = end.index + end[0].length;
    const from = m.index - before.length + start;
    const after = text.slice(m.index);
    const end = /[.!?]["”’)]?(?:\s|$)|\n\s*\n/u.exec(after);
    spans.push({ from, to: m.index + (end ? end.index + 1 : after.length), why: 'report' });
  }
  return spans;
}
const spanAt = (spans: readonly Span[], index: number) =>
  spans.find((s) => index >= s.from && index < s.to);

/** Inside a web address after its first "/": a slug, which the rebrand does not change (R-1.4). */
function inSlug(text: string, index: number): boolean {
  const start = text.slice(0, index).search(/\S+$/u);
  if (start < 0) return false;
  const run = text.slice(start, index);
  return /[a-z0-9]\.[a-z]{2,}[^\s]*\/|^https?:\/\//i.test(run);
}

// ---------------------------------------------------------------- legacy names (section 3)

const lineAt = (text: string, index: number) => {
  const from = text.lastIndexOf('\n', index - 1) + 1;
  const to = text.indexOf('\n', index);
  return text.slice(from, to < 0 ? text.length : to);
};
/** Among words in capitals (a heading), where "MOVE" is most likely the verb. */
function inCapitals(text: string, index: number, length: number): boolean {
  const line = lineAt(text, index);
  const at = index - (text.lastIndexOf('\n', index - 1) + 1);
  const around = line.slice(Math.max(0, at - 30), at) + line.slice(at + length, at + length + 30);
  const letters = around.replace(/[^\p{L}]/gu, '');
  return letters.length >= 4 && letters === letters.toUpperCase();
}

function legacyHits(page: number, text: string, spans: readonly Span[]): RuleHit[] {
  const hits: RuleHit[] = [];
  const taken: { from: number; to: number }[] = [];
  for (const base of TOKENS) {
    for (const m of text.matchAll(base.re)) {
      let index = m.index;
      let match = m[0];
      if (inSlug(text, index)) continue;
      const span = spanAt(spans, index);
      if (span?.why === 'report') continue;
      // Other things the same letters stand for.
      const near = text.slice(Math.max(0, index - 90), index + 90);
      if (base.token === 'MES' && /manufacturing\s+execution/i.test(near)) continue;
      if ((base.token === 'MCC' || base.token === 'MCN') && /\bMNC\b|country\s+code/i.test(near))
        continue;

      // The whole legacy name that starts here, when the name map lists one.
      let named: TokenBase['names'][number] | undefined;
      for (const n of base.names) {
        n.re.lastIndex = index;
        const full = n.re.exec(text);
        if (full && full[0].length >= match.length) {
          named = n;
          match = full[0];
          break;
        }
      }
      // "Tata Communications Vayu …": the company name in front is part of the old name.
      const lead = new RegExp(`${BRAND}\\s+$`).exec(text.slice(Math.max(0, index - 24), index));
      if (lead && base.rule === 'R-3.1') {
        index -= lead[0].length;
        match = text.slice(index, index + lead[0].length + match.length);
      }
      const to = index + match.length;
      if (taken.some((t) => index < t.to && to > t.from)) continue;
      taken.push({ from: index, to });

      let severity = base.severity;
      let confidence: Confidence = 'HIGH';
      let rule = base.rule;
      let issue: string;
      let fix: string | undefined;
      const shown = collapse(match);
      if (base.rule === 'R-2.6') {
        issue = `“${shown}” points back to a legacy brand. Owned content uses the new name only.`;
        fix = 'Remove the reference and keep the new name.';
      } else if (base.rule === 'R-3.2') {
        const full = base.token === 'MCC' ? 'Multi Cloud Connect' : 'Multi Cloud Network';
        issue = `The abbreviation “${base.token}” is not allowed anywhere in owned copy.`;
        fix = `Write “${full}” in full${/^\(/.test(text.slice(index - 1, index + 1)) ? ' and remove the bracket' : ''}.`;
      } else if (named && named.approved === null) {
        severity = 'REVIEW';
        rule = 'R-3.6';
        issue = `“${shown}” has no approved replacement (${(named.status ?? 'no name').toLowerCase()}): a person decides whether this content is retired.`;
      } else if (named?.approved) {
        issue = `The legacy name “${shown}” is still in the file.`;
        const words = nameStatusWords(named.status);
        fix = `Use “${named.approved}”${words ? ` (${words})` : ''}. After the first mention a shorter reference is fine.`;
      } else {
        issue = `The legacy sub-brand “${shown}” is still in the file.`;
        fix = BARE_FIX;
      }
      if (base.token === 'Commotion') {
        severity = 'REVIEW';
        rule = 'R-4.6';
        issue = `“${shown}”: the client has not decided whether the Commotion name stays.`;
        fix = named?.approved
          ? `Interim instruction: use “${named.approved}”.`
          : 'Interim instruction: where it means the platform, use “Tata Communications AI Platform”.';
      }
      if (span?.why === 'quote' && rule !== 'R-2.6' && severity !== 'REVIEW') {
        // A customer's or analyst's own words: decided case by case (R-5.13).
        severity = 'REVIEW';
        rule = 'R-5.13';
        issue = `A quotation contains the legacy name “${shown}”. Quotes are decided case by case.`;
        fix = undefined;
      }
      if (base.token === 'MOVE' && !named && !lead && inCapitals(text, index, match.length)) {
        severity = 'REVIEW';
        confidence = 'LOW';
        issue = '“MOVE” in a line of capitals may be the ordinary verb, not the legacy brand.';
        fix = undefined;
      }
      if (base.token === 'The Switch' && !named && /^\s+(to|from|of|is|in)\b/.test(text.slice(to)))
        confidence = 'LOW';
      if (base.token === 'MES' || base.token === 'THS' || base.token === 'MCC') {
        if (confidence === 'HIGH') confidence = 'MEDIUM';
      }
      if (confidence === 'LOW' && severity === 'BLOCKER') severity = 'REVIEW';
      // "IZO-powered", "Kaleyra's": taking the name out is not enough (R-6.12, R-6.6).
      const tail = text.slice(to, to + 14);
      if (fix && /^-\p{L}/u.test(tail))
        fix += ' Rewrite the hyphenated compound, do not just trim it.';
      if (fix && /^[’']s\b/.test(tail))
        fix += ' The possessive becomes “Tata Communications’” or “our”.';
      hits.push({
        rule,
        severity,
        page,
        index,
        match: shown,
        key: (named?.legacy ?? base.token).toLowerCase(),
        originKey: `token:${base.token.toLowerCase()}`,
        issue,
        ...(fix ? { fix } : {}),
        excerpt: excerptAt(text, index, match.length),
        confidence,
        kind: base.rule === 'R-2.6' ? 'remove' : 'legacy',
        ...(named ? { approved: named.approved ?? null, status: named.status ?? '' } : {}),
      });
    }
  }
  // Legacy names with no sub-brand token in them and nothing to replace them (R-3.6).
  for (const name of NO_REPLACEMENT_NAMES) {
    const re = new RegExp(`${NOT_BEFORE}${loosePattern(name)}${NOT_AFTER}`, 'giu');
    for (const m of text.matchAll(re)) {
      if (taken.some((t) => m.index < t.to && m.index + m[0].length > t.from)) continue;
      if (spanAt(spans, m.index)?.why === 'report' || inSlug(text, m.index)) continue;
      hits.push({
        rule: 'R-3.6',
        severity: 'REVIEW',
        page,
        index: m.index,
        match: collapse(m[0]),
        key: name.toLowerCase(),
        originKey: name.toLowerCase(),
        issue: `“${collapse(m[0])}” has no approved replacement: a person decides whether this content is retired.`,
        excerpt: excerptAt(text, m.index, m[0].length),
        confidence: 'MEDIUM',
        kind: 'legacy',
        approved: null,
        status: 'No replacement',
      });
    }
  }
  return hits;
}

// ---------------------------------------------------------------- approved names (section 4)

interface Product {
  /** The name after "Tata Communications". */
  product: string;
  approved: string;
  status: string;
  re: RegExp;
}

const ACCEPTED_ALSO = /Also accepted: ([^.]+)\./;
function buildProducts(): { products: Product[]; exact: Set<string> } {
  const exact = new Set<string>();
  const products: Product[] = [];
  const add = (approved: string, status: string) => {
    const product = approved.startsWith(`${BRAND} `) ? approved.slice(BRAND.length + 1) : approved;
    exact.add(product);
    // One-word names ("Cloud", "SMS") are category words too: their form is not checked.
    if (product.split(/\s+/).length < 2 || !approved.startsWith(`${BRAND} `)) return;
    products.push({
      product,
      approved,
      status,
      // Words may also be run together: “MultiCloud Connect”.
      re: new RegExp(`${NOT_BEFORE}${loosePattern(product, RUN)}${NOT_AFTER}`, 'giu'),
    });
  };
  for (const n of APPROVED_NAMES) {
    if (!n.approved) continue;
    add(n.approved, n.status);
    const also = ACCEPTED_ALSO.exec(n.note ?? '');
    if (also) for (const a of also[1]!.split(/,| or /)) add(a.trim(), n.status);
  }
  for (const extra of [
    'Tata Communications Customer Experience Platform',
    'Tata Communications AI Intelligence Platform',
    'Tata Communications Cyber Intelligence',
  ])
    add(extra, 'Interim');
  for (const p of PORTFOLIO_NAMES) add(p.name, 'Proposed');
  for (const p of PARTNER_NAMES) exact.add(p);
  products.sort((a, b) => b.product.length - a.product.length);
  return { products, exact };
}
const { products: PRODUCTS, exact: EXACT_PRODUCTS } = buildProducts();

/** Each main word starts with a capital: written as a name, not as an ordinary phrase. */
const titleCased = (s: string) =>
  s
    .split(/[\s-]+/)
    .filter((w) => w.length > 3)
    .every((w) => /^\p{Lu}/u.test(w));
const squash = (s: string) => s.toLowerCase().replace(/[\s-]+/g, '');

function formHits(page: number, text: string, spans: readonly Span[]): RuleHit[] {
  const hits: RuleHit[] = [];
  const taken: { from: number; to: number }[] = [];
  for (const p of PRODUCTS) {
    for (const m of text.matchAll(p.re)) {
      const to = m.index + m[0].length;
      if (taken.some((t) => m.index < t.to && to > t.from)) continue;
      taken.push({ from: m.index, to });
      const found = collapse(m[0]);
      if (EXACT_PRODUCTS.has(found)) continue;
      // A heading set in capitals is a way of setting type, not another form of the name.
      if (found === found.toUpperCase() && found === p.product.toUpperCase()) continue;
      if (spanAt(spans, m.index) || inSlug(text, m.index)) continue;
      const branded = new RegExp(`${BRAND}\\s+$`, 'i').test(
        text.slice(Math.max(0, m.index - 24), m.index),
      );
      // Without the company name, only a name written as a name with other spacing or hyphens
      // counts: "our private line" and "multi-cloud network" are ordinary phrases (11.12).
      const respaced =
        squash(found) === squash(p.product) && found.toLowerCase() !== p.product.toLowerCase();
      if (!branded && !(respaced && titleCased(found))) continue;
      const settled = p.status === 'Approved';
      hits.push({
        rule: settled ? 'R-4.1' : 'R-4.11',
        severity: settled ? 'MAJOR' : 'REVIEW',
        page,
        index: m.index,
        match: found,
        key: `form:${p.product.toLowerCase()}`,
        originKey: `form:${found.toLowerCase()}`,
        issue: settled
          ? `“${found}” is not the approved form of the name.`
          : `“${found}” differs from the name as proposed; the name is not final, so a person decides.`,
        fix: `Write “${branded ? p.approved : p.product}” exactly: same spelling, spacing and capitals.`,
        excerpt: excerptAt(text, m.index, m[0].length),
        confidence: 'HIGH',
        kind: 'form',
      });
    }
  }
  return hits;
}

// ---------------------------------------------------------------- simple patterns

interface PatternRule {
  rule: string;
  severity: QcSeverity;
  re: RegExp;
  kind: RuleHit['kind'];
  confidence?: Confidence;
  /** Skipped inside quotations and report titles. */
  owned?: boolean;
  issue: (m: RegExpMatchArray) => string;
  fix?: (m: RegExpMatchArray) => string;
  key?: (m: RegExpMatchArray) => string;
}

const TRADE_MARKS = ['WhatsApp', 'Webex', 'LoRaWAN', 'Kubernetes', 'NVIDIA', 'SAP HANA'];

const PATTERNS: PatternRule[] = [
  // R-4.7 Kubernetes.
  {
    rule: 'R-4.7',
    severity: 'MAJOR',
    kind: 'form',
    re: /Kubernetes\s+as\s+a\s+Services\b/giu,
    issue: () => '“Kubernetes as a Services” is not an approved name.',
    fix: () => 'Write “Kubernetes as a Service”.',
  },
  {
    rule: 'R-4.7',
    severity: 'MAJOR',
    kind: 'form',
    re: /Kubernetes\s+as\s+a\s+Service\s*\(CaaS\)/giu,
    issue: () => '“(CaaS)” after “Kubernetes as a Service” is an error.',
    fix: () => 'Use “KaaS” or remove the bracket; the client is to confirm which.',
  },
  {
    rule: 'R-4.7',
    severity: 'MAJOR',
    kind: 'form',
    re: /Tata\s+Communications\s+Kubernetes\s+cloud\s+platform/giu,
    issue: () => '“Tata Communications Kubernetes cloud platform” is not an approved name.',
    fix: () => 'Write “Tata Communications Kubernetes as a Service”.',
  },
  // R-4.9 other owners' trade marks.
  ...TRADE_MARKS.map((name): PatternRule => ({
    rule: 'R-4.9',
    severity: 'MINOR',
    kind: 'form',
    re: new RegExp(`${NOT_BEFORE}${escapeRe(name).replace(/ /g, '\\s+')}${NOT_AFTER}`, 'giu'),
    issue: (m) => `“${collapse(m[0])}” is not how the owner writes the trade mark.`,
    fix: () => `Write “${name}”.`,
    key: () => `tm:${name}`,
  })),
  // R-6.3 doubled words left by a replacement.
  {
    rule: 'R-6.3',
    severity: 'BLOCKER',
    kind: 'sentence',
    re: /Tata[ \t]+Communications[ \t]+Tata[ \t]+Communications/gu,
    issue: () => 'The company name is doubled.',
    fix: () => 'Keep “Tata Communications” once.',
  },
  {
    rule: 'R-6.3',
    severity: 'BLOCKER',
    kind: 'sentence',
    owned: true,
    confidence: 'MEDIUM',
    re: /(?<![\p{L}\p{N}])our[ \t]+Tata[ \t]+Communications(?![’'])/giu,
    issue: () => '“our” in front of the full name: a possessive plus the company name.',
    fix: () => 'Use the full name without “our”, or “our” with a descriptive reference.',
  },
  {
    rule: 'R-6.3',
    severity: 'BLOCKER',
    kind: 'sentence',
    confidence: 'MEDIUM',
    re: /(?<![\p{L}\p{N}])(Managed|Enterprise|Cloud|Media|Voice|Roaming|Signalling)[ \t]+\1(?![\p{L}\p{N}])/gu,
    issue: (m) => `“${m[1]}” is doubled.`,
    fix: (m) => `Keep “${m[1]}” once.`,
  },
  // R-6.6 possessives.
  {
    rule: 'R-6.6',
    severity: 'BLOCKER',
    kind: 'sentence',
    re: /Tata\s+Communications[’']s(?![\p{L}])/gu,
    issue: () => '“Tata Communications’s” is never used.',
    fix: () => 'Write “Tata Communications’” or “our”.',
  },
  // R-6.2 a sentence that breaks where the brand used to be.
  {
    rule: 'R-6.2',
    severity: 'BLOCKER',
    kind: 'sentence',
    confidence: 'MEDIUM',
    owned: true,
    re: /(?<![\p{L}\p{N}])(with|by|from|via|using|through|of|and)[ \t]+[.,;](?![.\d])/giu,
    issue: (m) => `The sentence breaks after “${m[1]}”: a name may have been taken out.`,
    fix: () => 'Complete the sentence with the new name or a descriptive reference.',
  },
  // R-6.7 what a removed name leaves behind.
  {
    rule: 'R-6.7',
    severity: 'BLOCKER',
    kind: 'sentence',
    re: /\([ \t]*\)/gu,
    issue: () => 'Empty brackets: an abbreviation or name was removed from them.',
    fix: () => 'Remove the brackets.',
  },
  // R-6.4 the article after a swap.
  {
    rule: 'R-6.4',
    severity: 'BLOCKER',
    kind: 'sentence',
    owned: true,
    re: /(?<![\p{L}\p{N}])an[ \t]+(Tata|Global|Multi|Managed|Private|Cloud|Total|Business|Media|Voice|Speciality|Programmable)(?![\p{L}])/gu,
    issue: (m) => `“an ${m[1]}”: the article no longer fits the new name.`,
    fix: (m) => `Write “a ${m[1]}”.`,
  },
  {
    rule: 'R-6.4',
    severity: 'BLOCKER',
    kind: 'sentence',
    owned: true,
    re: /(?<![\p{L}\p{N}])a[ \t]+(Edge|Enterprise|AI|IoT|Internet|IP|Industrial|eSIM|India)(?![\p{L}])/gu,
    issue: (m) => `“a ${m[1]}”: the article no longer fits the new name.`,
    fix: (m) => `Write “an ${m[1]}”.`,
  },
  // R-8.8 the company's own name.
  {
    rule: 'R-8.8',
    severity: 'MAJOR',
    kind: 'hygiene',
    owned: true,
    re: /(?<![\p{L}\p{N}])Tata\s+Communication(?![\p{L}])/gu,
    issue: () => '“Tata Communication” is missing its final “s”.',
    fix: () => 'Write “Tata Communications”.',
  },
  {
    rule: 'R-8.8',
    severity: 'MINOR',
    kind: 'hygiene',
    owned: true,
    re: /(?<![\p{L}\p{N}])(?:TATA\s+Communications|Tata\s?Comms?|TataCommunications)(?![\p{L}])/gu,
    issue: (m) => `“${collapse(m[0])}” is not how the company name is written.`,
    fix: () => 'Write “Tata Communications”.',
    key: () => 'company-name',
  },
  // R-8.9 placeholder text.
  {
    rule: 'R-8.9',
    severity: 'BLOCKER',
    kind: 'hygiene',
    re: /lorem\s+ipsum|\[\s*insert[^\]\n]{0,40}\]?|(?<![\p{L}\p{N}])(?:TBD|XX+)(?![\p{L}\p{N}])/giu,
    issue: (m) => `Placeholder text: “${collapse(m[0])}”.`,
    fix: () => 'Replace it with the final copy.',
    key: () => 'placeholder',
  },
  // R-8.3 a small word typed twice.
  {
    rule: 'R-8.3',
    severity: 'MINOR',
    kind: 'hygiene',
    owned: true,
    re: /(?<![\p{L}\p{N}])(the|to|a|an|of|and|in|for|is|on|with|our|your|that)[ \t]+\1(?![\p{L}\p{N}])/giu,
    issue: (m) => `“${collapse(m[0])}”: a word is repeated.`,
    fix: (m) => `Keep “${m[1]}” once.`,
    key: () => 'repeated-word',
  },
];

/** "TBD" and "XX" count only in capitals; the pattern is case-blind for "lorem ipsum". */
const placeholderOk = (m: string) => /^(?:TBD|XX+)$/i.test(m) && m !== m.toUpperCase();

function patternHits(page: number, text: string, spans: readonly Span[]): RuleHit[] {
  const hits: RuleHit[] = [];
  for (const p of PATTERNS) {
    for (const m of text.matchAll(p.re)) {
      const found = collapse(m[0]);
      if (p.rule === 'R-4.9' && (TRADE_MARKS.includes(found) || found === found.toUpperCase()))
        continue;
      if (p.rule === 'R-8.9' && placeholderOk(found)) continue;
      const span = spanAt(spans, m.index);
      if (span && (p.owned || span.why === 'report')) continue;
      if (inSlug(text, m.index)) continue;
      hits.push({
        rule: p.rule,
        severity: p.severity,
        page,
        index: m.index,
        match: found,
        key: p.key?.(m) ?? `${p.rule}:${found.toLowerCase()}`,
        originKey: `${p.rule}:${found.toLowerCase()}`,
        issue: p.issue(m),
        ...(p.fix ? { fix: p.fix(m) } : {}),
        excerpt: excerptAt(text, m.index, m[0].length),
        confidence: p.confidence ?? 'HIGH',
        kind: p.kind,
      });
    }
  }
  // R-4.10: new names carry no trade mark sign; only SafePass® keeps its mark.
  for (const m of text.matchAll(/Tata\s+Communications\s+[\p{L}\p{N}&\- ]{2,60}?[™®]/gu)) {
    const inner = collapse(m[0])
      .slice(BRAND.length + 1, -1)
      .trim();
    if (!EXACT_PRODUCTS.has(inner) || spanAt(spans, m.index)) continue;
    hits.push({
      rule: 'R-4.10',
      severity: 'MINOR',
      page,
      index: m.index,
      match: collapse(m[0]),
      key: 'trade-mark-sign',
      originKey: `tm-sign:${inner.toLowerCase()}`,
      issue: `A trade mark sign beside a new name: “${collapse(m[0])}”.`,
      fix: 'Remove the sign. Only “SafePass®” keeps its mark.',
      excerpt: excerptAt(text, m.index, m[0].length),
      confidence: 'HIGH',
      kind: 'form',
    });
  }
  return hits;
}

// ---------------------------------------------------------------- UK English (section 7)

const IZE =
  'organi|optimi|customi|prioriti|digitali|digiti|speciali|moderni|moneti|personali|centrali|standardi|virtuali|maximi|minimi|reali|recogni|utili|visuali|synchroni|authori|categori|summari|harmoni|revolutioni|capitali|emphasi|globali|locali|normali|finali|mobili|stabili|tokeni|containeri|operationali|democrati|industriali|commerciali|rationali|decentrali|initiali|incentivi|familiari|generali|materiali|neutrali|scrutini|subsidi|apologi|economi|energi|formali|memori|mechani|privati|publici|randomi|strategi|anonymi|monopoli|critici|minimali|characteri|coloni|computeri|crystalli|equali|fertili|hospitali|immuni|legitimi|liberali|mobili|nationali|populari|sensiti|sociali|sterili|symboli|theori|unioni|vandali|victimi|weaponi|cannibali|compartmentali|contextuali|conceptuali|institutionali|internationali|professionali|regionali|regulari|synthesi|systemati|transistori|productioni';
const US_RULES: { re: RegExp; uk: (m: RegExpMatchArray) => string }[] = [
  {
    re: new RegExp(`(?<![\\p{L}])(${IZE})z(e|es|ed|ing|er|ers|ation|ations)(?![\\p{L}])`, 'giu'),
    uk: (m) => `${m[1]}s${m[2]}`,
  },
  {
    re: /(?<![\p{L}])(anal|catal|paral)yz(e|es|ed|ing|er|ers)(?![\p{L}])/giu,
    uk: (m) => `${m[1]}ys${m[2]}`,
  },
  {
    re: /(?<![\p{L}])(col|behavi|fav|lab|hon|neighb|flav|harb|endeav|rum|hum|vap)or(s|ed|ing|ful|able|ite|ites|al|ally|less)?(?![\p{L}])/giu,
    uk: (m) => `${m[1]}our${m[2] ?? ''}`,
  },
  {
    re: /(?<![\p{L}])cent(er|ers)(?![\p{L}])/giu,
    uk: (m) => `cent${m[1] === 'er' ? 're' : 'res'}`,
  },
  { re: /(?<![\p{L}])centered(?![\p{L}])/giu, uk: () => 'centred' },
  {
    re: /(?<![\p{L}])(fib|theat|lit)(er|ers)(?![\p{L}])/giu,
    uk: (m) => `${m[1]}${m[2] === 'er' ? 're' : 'res'}`,
  },
  { re: /(?<![\p{L}])(def|off)ense(s)?(?![\p{L}])/giu, uk: (m) => `${m[1]}ence${m[2] ?? ''}` },
  {
    re: /(?<![\p{L}])(signal|model|travel|label|cancel|fuel|channel|level|dial|tunnel|total)(ed|ing|er|ers)(?![\p{L}])/giu,
    uk: (m) => `${m[1]}l${m[2]}`,
  },
  {
    re: /(?<![\p{L}])(fulfil|enrol)l(s|ment|ments)?(?![\p{L}])/giu,
    uk: (m) => `${m[1]}${m[2] ?? ''}`,
  },
  { re: /(?<![\p{L}])(skil|wil)lful(ly)?(?![\p{L}])/giu, uk: (m) => `${m[1]}ful${m[2] ?? ''}` },
  { re: /(?<![\p{L}])(catalog|analog)(s)?(?![\p{L}])/giu, uk: (m) => `${m[1]}ue${m[2] ?? ''}` },
  { re: /(?<![\p{L}])dialog(s)?(?![\p{L}])(?!\s+box)/giu, uk: (m) => `dialogue${m[1] ?? ''}` },
  { re: /(?<![\p{L}])specialt(y|ies)(?![\p{L}])/giu, uk: (m) => `specialit${m[1]}` },
  { re: /(?<![\p{L}])aging(?![\p{L}])/giu, uk: () => 'ageing' },
  { re: /(?<![\p{L}])gray(?![\p{L}])/giu, uk: () => 'grey' },
  {
    re: /(?<![\p{L}])(judg|acknowledg)ment(s)?(?![\p{L}])/giu,
    uk: (m) => `${m[1]}ement${m[2] ?? ''}`,
  },
  { re: /(?<![\p{L}])aluminum(?![\p{L}])/giu, uk: () => 'aluminium' },
  { re: /(?<![\p{L}])artifact(s)?(?![\p{L}])/giu, uk: (m) => `artefact${m[1] ?? ''}` },
  { re: /(?<![\p{L}])installment(s)?(?![\p{L}])/giu, uk: (m) => `instalment${m[1] ?? ''}` },
];
/** Other companies' product names keep their own spelling ("8x8 Contact Center", R-7.3). */
const OTHERS_PRODUCT =
  /(8x8|Cisco|Genesys|Amazon|AWS|Five9|Avaya|Zoom|Microsoft|Google|Twilio|Talkdesk|NICE|NiCE|Azure|Oracle|IBM|Equinix)[\p{L}\p{N} ]{0,40}$/u;

/** Keeps the capitals of the word found on the spelling offered. */
function matchCase(found: string, uk: string): string {
  if (found === found.toUpperCase()) return uk.toUpperCase();
  if (/^\p{Lu}/u.test(found)) return uk.charAt(0).toUpperCase() + uk.slice(1);
  return uk;
}

function spellingHits(page: number, text: string, spans: readonly Span[]): RuleHit[] {
  const hits: RuleHit[] = [];
  for (const r of US_RULES) {
    for (const m of text.matchAll(r.re)) {
      if (spanAt(spans, m.index) || inSlug(text, m.index)) continue;
      // Part of a web address, an e-mail address or a file name.
      if (/[@/._-]$/.test(text.slice(Math.max(0, m.index - 1), m.index))) continue;
      if (/^[@/_]|^\.\p{L}/u.test(text.slice(m.index + m[0].length, m.index + m[0].length + 2)))
        continue;
      if (
        /^cent/i.test(m[0]) &&
        OTHERS_PRODUCT.test(text.slice(Math.max(0, m.index - 48), m.index).replace(/\s+/g, ' '))
      )
        continue;
      const uk = matchCase(m[0], r.uk(m).toLowerCase());
      hits.push({
        rule: 'R-7.1',
        severity: 'MINOR',
        page,
        index: m.index,
        match: m[0],
        key: `us:${m[0].toLowerCase()}`,
        originKey: `us:${m[0].toLowerCase()}`,
        issue: `“${m[0]}” is the US spelling.`,
        fix: `Write “${uk}”.`,
        excerpt: excerptAt(text, m.index, m[0].length),
        confidence: 'HIGH',
        kind: 'spelling',
      });
    }
  }
  return hits;
}

// ---------------------------------------------------------------- one page, all rules

const tidy = (text: string) => text.replace(/[ \t\u00a0]+/g, ' ');

/** Every rule on one page of owned text, in reading order. */
export function scanPage(p: PageText): RuleHit[] {
  const text = tidy(p.text);
  const spans = excludedSpans(text);
  return [
    ...legacyHits(p.page, text, spans),
    ...formHits(p.page, text, spans),
    ...patternHits(p.page, text, spans),
    ...spellingHits(p.page, text, spans),
  ].sort((a, b) => a.index - b.index);
}

export const scanPages = (pages: readonly PageText[]): RuleHit[] => pages.flatMap(scanPage);

/** Passages left unchecked on a page, for the report (R-2.4). */
export function excludedPassages(pages: readonly PageText[], limit = 6): string[] {
  const out: string[] = [];
  for (const p of pages) {
    const text = tidy(p.text);
    for (const s of excludedSpans(text)) {
      if (s.why !== 'report' || out.length >= limit) continue;
      out.push(`p. ${p.page}: ${collapse(text.slice(s.from, s.to)).slice(0, 160)}`);
    }
  }
  return [...new Set(out)];
}

// ---------------------------------------------------------------- whose document it is (section 2)

export interface OwnershipResult {
  ownership: Ownership;
  /** The signals relied on, quoted. */
  evidence: string[];
}

const PUBLISHER_ALT = alt(PUBLISHERS);
const STRONG: { re: RegExp; what: string }[] = [
  {
    re: new RegExp(
      `(?:©|\\(c\\)|copyright)\\s*(?:\\d{4}(?:\\s*[–-]\\s*\\d{2,4})?,?\\s*)?(?:by\\s+)?(?:${PUBLISHER_ALT})(?![\\p{L}])[^\\n]{0,40}`,
      'iu',
    ),
    what: 'copyright line',
  },
  {
    re: /licensed\s+for\s+distribution\s+by[^\n]{0,40}|reprinted\s+with\s+permission[^\n]{0,40}|reproduced\s+with\s+permission[^\n]{0,40}|this\s+graphic\s+was\s+published\s+by[^\n]{0,60}/iu,
    what: 'licence wording',
  },
  { re: /IDC\s*#\s*[A-Z]{2,3}\d{5,}[^\n]{0,10}/u, what: 'document number' },
];
const PARTNER_COPYRIGHT =
  /(?:©|\(c\)|copyright)\s*(?:\d{4}(?:\s*[–-]\s*\d{2,4})?,?\s*)?(?:Cisco|Microsoft|Zoom|Google|Genesys|NiCE|NICE|Amazon|AWS)(?![\p{L}])[^\n]{0,40}/iu;
const OWNED_COPYRIGHT =
  /(?:©|\(c\)|copyright)\s*(?:\d{4}(?:\s*[–-]\s*\d{2,4})?,?\s*)?Tata\s+Communications[^\n]{0,40}|Tata\s+Communications\s+(?:Limited|Ltd)\.?[^\n]{0,20}All\s+rights\s+reserved/iu;

/**
 * Whose document this is, from what its text says (R-2.1, R-2.2). Third-party reports are never
 * edited and never checked inside; an owned document that cites one is checked around the
 * citation. With no publisher's mark at all the file is taken as Tata Communications' own: the
 * asset list is the company's own resource library.
 */
export function classifyOwnership(
  pages: readonly PageText[],
  hints: { resourceType?: string | null } = {},
): OwnershipResult {
  const all = pages.map((p) => tidy(p.text)).join('\n');
  const opening = pages
    .slice(0, 2)
    .map((p) => tidy(p.text))
    .join('\n');
  const evidence: string[] = [];
  const strong = STRONG.flatMap((s) => {
    const m = s.re.exec(all);
    return m ? [`${s.what}: “${collapse(m[0]).slice(0, 120)}”`] : [];
  });
  const owned = OWNED_COPYRIGHT.exec(all);
  const format = new RegExp(FORMAT_RE.source, 'iu').exec(opening);
  const formatAnywhere = new RegExp(FORMAT_RE.source, 'iu').exec(all);
  const partner = PARTNER_COPYRIGHT.exec(all);
  const analystType = /analyst/i.test(hints.resourceType ?? '');

  if (strong.length > 0 && !owned) {
    return { ownership: 'THIRD-PARTY', evidence: strong };
  }
  if (owned) evidence.push(`Tata Communications copyright: “${collapse(owned[0]).slice(0, 100)}”`);
  if (strong.length > 0) return { ownership: 'MIXED', evidence: [...evidence, ...strong] };
  if (partner && !owned) {
    return {
      ownership: 'UNCERTAIN',
      evidence: [`partner copyright: “${collapse(partner[0]).slice(0, 100)}”`],
    };
  }
  if (format && !owned) {
    const quoted = `report format on the opening pages: “${collapse(format[0])}”`;
    return analystType
      ? {
          ownership: 'THIRD-PARTY',
          evidence: [quoted, `resource type “${hints.resourceType}” in the asset list`],
        }
      : { ownership: 'UNCERTAIN', evidence: [quoted, 'no Tata Communications copyright line'] };
  }
  if (analystType && !owned) {
    return {
      ownership: 'UNCERTAIN',
      evidence: [
        `resource type “${hints.resourceType}” in the asset list, with no publisher's mark in the text`,
      ],
    };
  }
  if (formatAnywhere) {
    return {
      ownership: 'MIXED',
      evidence: [...evidence, `cites a third-party report: “${collapse(formatAnywhere[0])}”`],
    };
  }
  if (evidence.length === 0) evidence.push('no third-party publisher’s mark found in the text');
  return { ownership: 'OWNED', evidence };
}

// ---------------------------------------------------------------- comparing with the original (2A)

const WORD_RE = /[\p{L}\p{N}][\p{L}\p{N}'’&+-]*/gu;
function wordBag(pages: readonly PageText[]): Map<string, number> {
  const bag = new Map<string, number>();
  for (const p of pages) {
    for (const m of p.text.toLowerCase().matchAll(WORD_RE)) bag.set(m[0], (bag.get(m[0]) ?? 0) + 1);
  }
  return bag;
}
const bagSize = (bag: Map<string, number>) => [...bag.values()].reduce((a, b) => a + b, 0);
/** A word as it is compared: without hyphens and apostrophes, which line breaks move about. */
const plainWord = (w: string) => w.replace(/[-’']/g, '');

/**
 * Words that are in one text and not the other, counting repeats. Two files of the same
 * document can break a line inside a word or lose the space between two: "branch-" and
 * "to-cloud" on one side are "branch-to-cloud" on the other, so words that only differ by where
 * they were joined or split are not differences.
 */
function bagDifference(a: Map<string, number>, b: Map<string, number>) {
  const surplus = (x: Map<string, number>, y: Map<string, number>) => {
    const out = new Map<string, number>();
    for (const [word, n] of x) {
      const key = plainWord(word);
      if (key) out.set(key, (out.get(key) ?? 0) + n);
    }
    for (const [word, n] of y) {
      const key = plainWord(word);
      if (key && out.has(key)) out.set(key, out.get(key)! - n);
    }
    for (const [key, n] of out) if (n <= 0) out.delete(key);
    return out;
  };
  // What each side has more of, by plain word.
  const plainA = new Map<string, number>();
  const plainB = new Map<string, number>();
  for (const [w, n] of a) plainA.set(plainWord(w), (plainA.get(plainWord(w)) ?? 0) + n);
  for (const [w, n] of b) plainB.set(plainWord(w), (plainB.get(plainWord(w)) ?? 0) + n);
  const onlyA = surplus(plainA, plainB);
  const onlyB = surplus(plainB, plainA);
  const take = (pool: Map<string, number>, key: string) => {
    const n = (pool.get(key) ?? 0) - 1;
    if (n <= 0) pool.delete(key);
    else pool.set(key, n);
  };
  /** The parts of `word` when it is two or three words of `pool` run together. */
  const parts = (word: string, pool: Map<string, number>, depth = 0): string[] | null => {
    for (let i = 1; i < word.length; i++) {
      const head = word.slice(0, i);
      if (!pool.has(head)) continue;
      const tail = word.slice(i);
      if (pool.has(tail) && (tail !== head || pool.get(head)! > 1)) return [head, tail];
      const rest = depth < 1 ? parts(tail, pool, depth + 1) : null;
      if (rest && !rest.includes(head)) return [head, ...rest];
    }
    return null;
  };
  for (const [whole, pieces] of [
    [onlyA, onlyB],
    [onlyB, onlyA],
  ] as const) {
    for (const word of [...whole.keys()].sort((x, y) => y.length - x.length)) {
      while (whole.has(word)) {
        const found = parts(word, pieces);
        if (!found) break;
        take(whole, word);
        for (const part of found) take(pieces, part);
      }
    }
  }
  // A letter or two apart ("benefts" for "benefits", where one file lost a ligature): the same
  // word read differently, or a typing error put right. Not worth a finding on its own.
  if (onlyA.size + onlyB.size <= MAX_FUZZY_WORDS) {
    for (const word of [...onlyA.keys()]) {
      if (word.length < 5) continue;
      const twin = [...onlyB.keys()].find(
        (other) =>
          other.length >= 5 &&
          Math.abs(other.length - word.length) <= 2 &&
          other[0] === word[0] &&
          nearlySame(word, other),
      );
      if (!twin) continue;
      const n = Math.min(onlyA.get(word)!, onlyB.get(twin)!);
      for (let i = 0; i < n; i++) {
        take(onlyA, word);
        take(onlyB, twin);
      }
    }
  }
  const words = [...new Set([...onlyA.keys(), ...onlyB.keys()])];
  const n = [...onlyA.values(), ...onlyB.values()].reduce((x, y) => x + y, 0);
  return { n, words };
}
const MAX_FUZZY_WORDS = 600;
/** At most two letters added, dropped or changed between two words. */
function nearlySame(a: string, b: string): boolean {
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    let best = i;
    for (let j = 1; j <= b.length; j++) {
      const cost = Math.min(
        prev[j]! + 1,
        row[j - 1]! + 1,
        prev[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1),
      );
      row.push(cost);
      best = Math.min(best, cost);
    }
    if (best > 2) return false;
    prev = row;
  }
  return prev[b.length]! <= 2;
}
/** Sub-brands as plain words: one of these among the differing words is a name that was edited. */
const TOKEN_WORDS = new Set(
  LEGACY_TOKENS.filter((t) => !t.token.includes(' ') && t.token !== 'MOVE').map((t) =>
    plainWord(t.token.toLowerCase()),
  ),
);
const sameText = (a: readonly PageText[], b: readonly PageText[]) =>
  collapse(a.map((p) => p.text).join(' ')) === collapse(b.map((p) => p.text).join(' '));

const COPYRIGHT_LINE = /(?:©|\(c\)|copyright\s+©?)\s*\d{4}[^\n]{0,80}/giu;
const copyrightLines = (pages: readonly PageText[]) =>
  new Set(
    pages.flatMap((p) => [...tidy(p.text).matchAll(COPYRIGHT_LINE)].map((m) => collapse(m[0]))),
  );

// ---------------------------------------------------------------- the report (section 10)

export interface RulebookSummary {
  /** Null when no original could be compared. */
  legacyInOriginal: number | null;
  legacyReplaced: number | null;
  legacyNotReplaced: number | null;
  introduced: number | null;
  preExisting: number | null;
}

export interface RulebookResult extends OwnershipResult {
  findings: FileFinding[];
  summary: RulebookSummary;
  excluded: string[];
  notes: string[];
}

export interface RulebookInput {
  /** The new file's text. */
  pages: readonly PageText[];
  /** The original's text, when it could be read. */
  original?: readonly PageText[] | null;
  resourceType?: string | null;
  /** Hits of the new file found already (the server scans page by page); else scanned here. */
  hits?: readonly RuleHit[];
  originalHits?: readonly RuleHit[];
  /**
   * A page of the company's own website (I106): always the company's own, its "pages" are parts
   * of one web page (so findings carry no page numbers), and it has no footer to compare.
   */
  web?: boolean;
}

/** Occurrences listed one by one before the rest of a repeated finding is counted. */
const LISTED_EACH = 6;
const listPages = (pages: number[]) => {
  const unique = [...new Set(pages)].sort((a, b) => a - b);
  return unique.length <= 8
    ? unique.join(', ')
    : `${unique.slice(0, 8).join(', ')} and ${unique.length - 8} more`;
};
const times = (n: number) => (n === 1 ? 'once' : `${n} times`);

const finding = (
  f: Omit<FileFinding, 'source' | 'category'> & { category?: string },
): FileFinding => ({
  source: 'rules',
  category: 'NAMING',
  ...f,
});
const SEVERITY_ORDER: Record<QcSeverity, number> = { BLOCKER: 0, MAJOR: 1, REVIEW: 2, MINOR: 3 };

function countBy<T>(items: readonly T[], key: (t: T) => string): Map<string, number> {
  const out = new Map<string, number>();
  for (const i of items) out.set(key(i), (out.get(key(i)) ?? 0) + 1);
  return out;
}

/**
 * The rulebook's verdict on a new file: the findings, each with its rule, severity and origin
 * against the original, and the counts the report gives (section 10).
 */
export function rulebookFindings(input: RulebookInput): RulebookResult {
  const { pages } = input;
  const original = input.original && input.original.length > 0 ? input.original : null;
  const own: OwnershipResult = input.web
    ? { ownership: 'OWNED', evidence: ['a page of the company’s own website'] }
    : classifyOwnership(pages, { resourceType: input.resourceType ?? null });
  const web = input.web === true;
  /** Where a repeated finding is, for a file; a web page's parts have names, not numbers. */
  const onPages = (list: number[]) =>
    web ? '' : ` (page${new Set(list).size === 1 ? '' : 's'} ${listPages(list)})`;
  const findings: FileFinding[] = [];
  const notes: string[] = [];
  const none: RulebookSummary = {
    legacyInOriginal: null,
    legacyReplaced: null,
    legacyNotReplaced: null,
    introduced: null,
    preExisting: null,
  };
  if (!original) notes.push('No original could be compared (R-C.12).');

  if (own.ownership === 'THIRD-PARTY') {
    // Never checked inside; only that nothing in it was changed (R-2.3, R-C.9).
    if (original) {
      const a = wordBag(original);
      const diff = bagDifference(a, wordBag(pages));
      const share = diff.n / Math.max(1, bagSize(a));
      if (diff.n > 0) {
        // An old name among the differing words is an edit, however small. Otherwise a word or
        // two may only be how the two files store their text, and a text that differs
        // throughout is more likely another document or edition than an edit.
        const names = diff.words.filter((w) => TOKEN_WORDS.has(w));
        const kind =
          share > 0.3 && diff.n >= 100
            ? 'other'
            : names.length > 0
              ? 'names'
              : share <= 0.005
                ? 'slight'
                : 'edited';
        const listed = [...names, ...diff.words.filter((w) => !names.includes(w))].slice(0, 8);
        const count = `${diff.n} word${diff.n === 1 ? '' : 's'}`;
        findings.push(
          finding({
            rule: 'R-C.9',
            severity: kind === 'names' || kind === 'edited' ? 'BLOCKER' : 'REVIEW',
            confidence: kind === 'names' ? 'HIGH' : kind === 'edited' ? 'MEDIUM' : 'LOW',
            category: 'OTHER',
            message:
              kind === 'names'
                ? `Third-party document edited: old names were changed inside it (${count} differ from the original). Nothing in a third-party report may be changed.`
                : kind === 'edited'
                  ? `Third-party document edited: ${count} differ from the original. Nothing in a third-party report may be changed.`
                  : kind === 'other'
                    ? `The text is very different from the original (${count}): this may be another document or edition. A third-party report is linked exactly as published.`
                    : `The text differs slightly from the original (${count}): this may only be how the two files store their text. Nothing in a third-party report may be changed.`,
            excerpt: `Words that differ: ${listed.join(', ')}`,
            fix: 'Restore the original document. The new names go on the page that hosts it, with a disclaimer.',
          }),
        );
      }
    }
    notes.push(
      'Third-party document: nothing inside it was checked. The page that hosts it carries the new names and a disclaimer (R-2.3).',
    );
    return { ...own, findings, summary: none, excluded: [], notes };
  }
  if (own.ownership === 'UNCERTAIN') {
    findings.push(
      finding({
        rule: 'R-2.5',
        severity: 'REVIEW',
        confidence: 'LOW',
        category: 'OTHER',
        message:
          'It is not clear whether Tata Communications or another organisation published this document, so it was not checked. A person decides.',
        excerpt: own.evidence.join('; '),
      }),
    );
    return { ...own, findings, summary: none, excluded: [], notes };
  }

  const hits = input.hits ?? scanPages(pages);
  const originalHits = original ? (input.originalHits ?? scanPages(original)) : null;
  const before = originalHits ? countBy(originalHits, (h) => h.originKey) : null;
  const origin = (h: RuleHit): FindingOrigin | undefined => {
    if (!before) return undefined;
    if (!before.has(h.originKey)) return 'INTRODUCED';
    return h.kind === 'legacy' || h.kind === 'remove' ? 'NOT REPLACED' : 'PRE-EXISTING';
  };

  // The same thing found again and again is listed a few times, then counted.
  const groups = new Map<string, RuleHit[]>();
  for (const h of hits) {
    const k = `${h.rule}|${h.key}`;
    groups.set(k, [...(groups.get(k) ?? []), h]);
  }
  for (const group of groups.values()) {
    const first = group[0]!;
    const o = origin(first);
    const each = first.kind === 'spelling' || first.key === 'repeated-word' ? 0 : LISTED_EACH;
    const base = {
      rule: first.rule,
      severity: first.severity,
      confidence: first.confidence,
      ...(o ? { origin: o } : {}),
      ...(first.fix ? { fix: first.fix } : {}),
    };
    if (each === 0) {
      findings.push(
        finding({
          ...base,
          category: 'OTHER',
          message:
            group.length === 1
              ? first.issue
              : `${first.issue} It appears ${times(group.length)}${onPages(group.map((g) => g.page))}.`,
          page: first.page,
          excerpt: first.excerpt,
          match: first.match,
        }),
      );
      continue;
    }
    for (const h of group.slice(0, each)) {
      findings.push(
        finding({
          ...base,
          category:
            h.kind === 'legacy' || h.kind === 'form' || h.kind === 'remove' ? 'NAMING' : 'OTHER',
          message: h.issue,
          page: h.page,
          excerpt: h.excerpt,
          match: h.match,
        }),
      );
    }
    const rest = group.slice(each);
    if (rest.length > 0) {
      findings.push(
        finding({
          ...base,
          category: first.kind === 'legacy' ? 'NAMING' : 'OTHER',
          message: `“${first.match}” appears ${times(rest.length)} more${onPages(rest.map((g) => g.page))}.`,
          match: first.match,
        }),
      );
    }
  }

  const summary = { ...none };
  if (original && originalHits) {
    const isLegacy = (h: RuleHit) => h.kind === 'legacy' || h.kind === 'remove';
    const inOriginal = originalHits.filter(isLegacy).length;
    const carried = hits.filter((h) => isLegacy(h) && before!.has(h.originKey)).length;
    summary.legacyInOriginal = inOriginal;
    summary.legacyNotReplaced = Math.min(carried, inOriginal);
    summary.legacyReplaced = inOriginal - summary.legacyNotReplaced;
    summary.introduced = hits.filter((h) => !before!.has(h.originKey)).length;
    summary.preExisting = hits.filter((h) => !isLegacy(h) && before!.has(h.originKey)).length;

    if (inOriginal > 0 && sameText(original, pages)) {
      // R-C.13: the file has not been updated at all.
      findings.unshift(
        finding({
          rule: 'R-C.13',
          severity: 'BLOCKER',
          confidence: 'HIGH',
          origin: 'NOT REPLACED',
          message: `No changes made: the text is the same as the original, which has ${inOriginal} legacy name${inOriginal === 1 ? '' : 's'}.`,
          fix: 'Link the updated file, not the original.',
        }),
      );
    } else {
      const was = bagSize(wordBag(original));
      const now = bagSize(wordBag(pages));
      if (was >= 200 && now < was * 0.8) {
        findings.push(
          finding({
            rule: 'R-C.3',
            severity: 'REVIEW',
            confidence: 'LOW',
            category: 'OTHER',
            message: `Content may be missing: the new file has ${now} words, the original ${was}. The brief is a name change, not a rewrite.`,
          }),
        );
      }
    }
    // Footers and copyright lines are not part of the rebrand (R-9.2).
    const oldLines = copyrightLines(original);
    const changed = [...copyrightLines(pages)].filter((l) => !oldLines.has(l));
    if (!web && oldLines.size > 0 && changed.length > 0) {
      findings.push(
        finding({
          rule: 'R-9.2',
          severity: 'REVIEW',
          confidence: 'MEDIUM',
          category: 'OTHER',
          message:
            'The copyright line differs from the original. Footers and copyright lines are not part of the rebrand; confirm the change is wanted.',
          excerpt: changed[0]!.slice(0, 160),
        }),
      );
    }
  }
  findings.sort((a, b) => SEVERITY_ORDER[a.severity!] - SEVERITY_ORDER[b.severity!]);
  return { ...own, findings, summary, excluded: excludedPassages(pages), notes };
}

// ---------------------------------------------------------------- severity and verdict

/** How much a reminder weighs when it carries no rule of its own. */
export function findingSeverity(f: FileFinding): QcSeverity {
  if (f.severity) return f.severity;
  if (f.source === 'text' && f.category === 'NAMING') return 'BLOCKER';
  if (f.source === 'layout') return 'MAJOR';
  return f.source === 'links' ? 'MINOR' : 'REVIEW';
}

export type SeverityCounts = Record<QcSeverity, number>;

export function severityCounts(findings: readonly FileFinding[]): SeverityCounts {
  const counts: SeverityCounts = { BLOCKER: 0, MAJOR: 0, MINOR: 0, REVIEW: 0 };
  for (const f of findings) counts[findingSeverity(f)]++;
  return counts;
}

/** Errors are what fail QC: blockers and majors (rulebook, severity levels). */
export const errorCount = (findings: readonly FileFinding[]) => {
  const c = severityCounts(findings);
  return c.BLOCKER + c.MAJOR;
};

/** Verdict logic of section 10. */
export function qcVerdict(
  findings: readonly FileFinding[],
  ownership: Ownership | null,
): QcVerdict {
  const c = severityCounts(findings);
  if (c.BLOCKER + c.MAJOR > 0) return 'FAIL';
  if (ownership === 'THIRD-PARTY') return 'NOT CHECKED (THIRD-PARTY)';
  if (ownership === 'UNCERTAIN' || c.REVIEW > 0) return 'HOLD FOR REVIEW';
  return c.MINOR > 0 ? 'PASS WITH CORRECTIONS' : 'PASS';
}

// ---------------------------------------------------------------- suggested changes

export interface SuggestedName {
  /** The name as the original writes it. */
  legacy: string;
  /** What replaces it; null when the name map has no one-to-one name. */
  approved: string | null;
  status: string | null;
  rule: string;
  severity: QcSeverity;
  guidance: string;
  count: number;
  pages: number[];
  /** On a web page: the parts of the page it is in, instead of page numbers. */
  where?: string[];
  excerpt: string;
}

export interface SuggestedOther {
  rule: string;
  severity: QcSeverity;
  text: string;
  guidance: string;
  count: number;
  pages: number[];
  where?: string[];
  excerpt: string;
}

export interface SuggestedChanges extends OwnershipResult {
  /** One line for the top of the box. */
  headline: string;
  names: SuggestedName[];
  /** References to remove, forms to correct, spelling: everything that is not a name swap. */
  other: SuggestedOther[];
  /** What to watch while making the changes. */
  reminders: string[];
}

export const CHANGE_REMINDERS = [
  'Read every sentence again after changing a name: it must still make sense and say the same thing. A straight find-and-replace is not enough.',
  'Use the full name (“Tata Communications …”) at the first mention, then a shorter reference such as “our … solution”.',
  'Check “a” and “an”, plural verbs and possessives next to each new name, and remove any “™”, “+” or empty brackets left behind.',
  'Do not add “formerly known as” lines, and write no new abbreviations: “Multi Cloud Connect” in full, never “MCC”.',
  'Category words such as SD-WAN, SASE, CPaaS, SMS or Kubernetes stay as they are: do not put the brand in front of them.',
  'Leave quotations, the titles of analyst reports, footers and copyright lines exactly as they are.',
  'UK English throughout: “centre”, “optimise”, “signalling”, “fibre”.',
];

/**
 * A quick gist of what should change in a document, read from its original: the old names it
 * holds and what each becomes, then the smaller corrections.
 */
export function suggestedChanges(input: {
  pages: readonly PageText[];
  resourceType?: string | null;
  hits?: readonly RuleHit[];
  /** A page of the company's own website: always its own, and its parts are not pages. */
  web?: boolean;
}): SuggestedChanges {
  const own: OwnershipResult = input.web
    ? { ownership: 'OWNED', evidence: ['a page of the company’s own website'] }
    : classifyOwnership(input.pages, { resourceType: input.resourceType ?? null });
  if (own.ownership === 'THIRD-PARTY') {
    return {
      ...own,
      headline:
        'This is a third-party document: change nothing inside it. Old names in it are expected and stay.',
      names: [],
      other: [],
      reminders: [
        'Link the document exactly as the publisher issued it.',
        'The page that hosts it uses the new names and carries a disclaimer: “[Legacy name] is now [approved name].”',
      ],
    };
  }
  if (own.ownership === 'UNCERTAIN') {
    return {
      ...own,
      headline:
        'It is not clear who published this document. Ask your lead before changing anything: a third-party or partner document is not edited.',
      names: [],
      other: [],
      reminders: [],
    };
  }
  const hits = input.hits ?? scanPages(input.pages);
  const groups = new Map<string, RuleHit[]>();
  for (const h of hits) {
    const k = `${h.rule}|${h.key}`;
    groups.set(k, [...(groups.get(k) ?? []), h]);
  }
  const names: SuggestedName[] = [];
  const other: SuggestedOther[] = [];
  for (const group of groups.values()) {
    const h = group[0]!;
    const shared = {
      rule: h.rule,
      severity: h.severity,
      count: group.length,
      pages: [...new Set(group.map((g) => g.page))].sort((a, b) => a - b),
      excerpt: h.excerpt,
    };
    if (h.kind === 'legacy') {
      names.push({
        ...shared,
        legacy: h.match,
        approved: h.approved ?? null,
        status: h.status || null,
        guidance: h.fix ?? h.issue,
      });
    } else {
      other.push({ ...shared, text: h.match, guidance: h.fix ? `${h.issue} ${h.fix}` : h.issue });
    }
  }
  const bySeverity = <T extends { severity: QcSeverity; count: number }>(a: T, b: T) =>
    SEVERITY_ORDER[a.severity] - SEVERITY_ORDER[b.severity] || b.count - a.count;
  names.sort(bySeverity);
  other.sort(bySeverity);
  const total = names.reduce((n, x) => n + x.count, 0);
  const pageCount = new Set(names.flatMap((n) => n.pages)).size;
  const headline =
    total === 0
      ? other.length === 0
        ? 'No old names were found in the original’s text. Check logos, images and diagrams by eye.'
        : 'No old names were found in the original’s text; a few smaller corrections are listed below.'
      : `${total} old name${total === 1 ? '' : 's'} to change (${names.length} different name${names.length === 1 ? '' : 's'})${input.web ? '' : ` on ${pageCount} page${pageCount === 1 ? '' : 's'}`}${other.length > 0 ? `, and ${other.length} smaller correction${other.length === 1 ? '' : 's'}` : ''}.`;
  return { ...own, headline, names, other, reminders: CHANGE_REMINDERS };
}

/** Old names in an asset's own name: a hint for images, whose text the tracker cannot read. */
export function namesInTitle(title: string): SuggestedName[] {
  return suggestedChanges({ pages: [{ page: 1, text: title }] }).names;
}

// ---------------------------------------------------------------- for the web-page rules

/** "Tata Communications" followed by an approved product name: the full nomenclature. */
export const fullNamePattern = () =>
  new RegExp(
    `Tata\\s+Communications\\s+(?:${[...EXACT_PRODUCTS]
      .filter((p) => !p.includes(BRAND))
      .sort((a, b) => b.length - a.length)
      .map((p) => escapeRe(p).replace(/ /g, '\\s+'))
      .join('|')})(?![\\p{L}\\p{N}])`,
    'gu',
  );

// ---------------------------------------------------------------- how old a document is

const YEAR_LINE = /(?:©|\(c\)|copyright)[^\n]{0,90}/giu;
/**
 * The year a document is dated by its copyright line ("© 2021 Tata Communications"), the latest
 * when it has several. Null when it carries none. Years outside 1995 to next year are not dates.
 */
export function copyrightYear(pages: readonly PageText[], now = new Date()): number | null {
  let latest: number | null = null;
  for (const p of pages) {
    for (const line of tidy(p.text).matchAll(YEAR_LINE)) {
      for (const y of line[0].matchAll(/(?<!\d)(19|20)\d{2}(?!\d)/g)) {
        const year = Number(y[0]);
        if (year < 1995 || year > now.getUTCFullYear() + 1) continue;
        if (latest === null || year > latest) latest = year;
      }
    }
  }
  return latest;
}

/**
 * The copyright line a document is dated by: the one carrying the latest year, as written in the
 * file (0.23.0, shown to the client beside the year). Null when it carries none.
 */
export function copyrightLine(pages: readonly PageText[], now = new Date()): string | null {
  let latest: number | null = null;
  let found: string | null = null;
  for (const p of pages) {
    for (const line of tidy(p.text).matchAll(YEAR_LINE)) {
      for (const y of line[0].matchAll(/(?<!\d)(19|20)\d{2}(?!\d)/g)) {
        const year = Number(y[0]);
        if (year < 1995 || year > now.getUTCFullYear() + 1) continue;
        if (latest === null || year > latest) {
          latest = year;
          found = collapse(line[0]);
        }
      }
    }
  }
  return found;
}

export interface AssetAge {
  /** The year the asset is dated, or null when its file carries no copyright line. */
  year: number | null;
  /** What the year was read from: the copyright line in the file. */
  basis: 'copyright' | null;
  /** Dated before the cut-off year: no change for now, it can be used as it is. */
  old: boolean;
  cutoff: number;
}

/**
 * How old an asset is: by its file's copyright year and nothing else (Amit, 23 Nov 2026). An
 * asset whose file has no copyright line, or has not been read, has no date and is never
 * marked as old: the sheet's published date may only say when it was put on the website.
 */
export function assetAge(asset: { copyrightYear: number | null }, cutoff: number): AssetAge {
  const year = asset.copyrightYear;
  return {
    year,
    basis: year !== null ? 'copyright' : null,
    old: year !== null && year < cutoff,
    cutoff,
  };
}
