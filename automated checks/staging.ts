// Staging URL matching and preview (PRD §3.3 FR-C.2–C.6, C24, AC 3). Pure: the API classifies
// pasted or uploaded rows against the pages, shows the preview, and classifies again when saving,
// so nothing is saved from a stale preview.
import { checkUrl, normaliseUrl } from './url';

export const STAGING_OUTCOMES = [
  'NEW',
  'CHANGE',
  'SAME',
  'UNMATCHED',
  'AMBIGUOUS',
  'DUPLICATE',
  'INVALID',
] as const;
export type StagingOutcome = (typeof STAGING_OUTCOMES)[number];

export const STAGING_OUTCOME_LABELS: Record<StagingOutcome, string> = {
  NEW: 'New',
  CHANGE: 'Change',
  SAME: 'Same',
  UNMATCHED: 'Unmatched',
  AMBIGUOUS: 'Ambiguous',
  DUPLICATE: 'Duplicate',
  INVALID: 'Invalid',
};

/** One pasted or uploaded row. */
export interface StagingInput {
  /** 1-based line (paste) or spreadsheet row (upload). */
  line: number;
  pageId?: string;
  liveUrl?: string;
  stagingUrl: string;
}

export interface StagingPage {
  id: string;
  liveUrlNorm: string;
  stagingUrl: string | null;
}

export interface StagingRow {
  line: number;
  input: StagingInput;
  outcome: StagingOutcome;
  /** The page the row applies to (NEW, CHANGE, SAME, and DUPLICATE when matched). */
  pageId: string | null;
  /** Pages the staging path matches (AMBIGUOUS). */
  candidates: string[];
  /** The staging URL the page has now. */
  current: string | null;
  /** The staging URL to save: trimmed, as given. */
  stagingUrl: string;
  /** How the page was found. */
  matchedBy: 'PAGE_ID' | 'LIVE_URL' | 'PATH' | 'CHOSEN' | null;
  reason: string | null;
  /** Saving it replaces an existing value, so it needs a tick on the row (FR-C.5). */
  needsTick: boolean;
}

const PAGE_ID = /^TC-\d{4,}$/i;

/**
 * Splits pasted text into rows (FR-C.2). Each line is one of:
 *   staging URL · live URL ⇥ staging URL · Page ID ⇥ staging URL
 * Tabs (from a spreadsheet), commas or spaces separate the two values. Blank lines are skipped.
 */
export function parseStagingPaste(text: string): StagingInput[] {
  const rows: StagingInput[] = [];
  text.split(/\r?\n/).forEach((raw, i) => {
    const line = raw.trim();
    if (!line) return;
    const parts = (line.includes('\t') ? line.split('\t') : line.split(/[\s,]+/))
      .map((p) => p.trim())
      .filter(Boolean);
    const stagingUrl = parts[parts.length - 1]!;
    const key = parts.length > 1 ? parts[0]! : undefined;
    rows.push({
      line: i + 1,
      stagingUrl,
      ...(key && PAGE_ID.test(key) ? { pageId: key.toUpperCase() } : key ? { liveUrl: key } : {}),
    });
  });
  return rows;
}

/** The comparison key for staging URLs (case of the path kept, trailing slash ignored). */
export function stagingKey(url: string): string | null {
  const n = normaliseUrl(url);
  return n.ok ? n.url.norm : null;
}

function validStaging(url: string, allowedHosts: readonly string[]): string | null {
  if (!/^https:\/\//i.test(url.trim())) return 'Staging URLs must start with https://.';
  const checked = checkUrl(url, allowedHosts);
  return checked.ok ? null : checked.reason;
}

/**
 * Classifies rows (FR-C.4, FR-C.5). Matching order: Page ID, then live URL, then a staging
 * path equal to a page's live path; `chosen` (line → Page ID) is a person's pick for an
 * unmatched or ambiguous row and wins over matching.
 */
export function classifyStaging(
  inputs: readonly StagingInput[],
  pages: readonly StagingPage[],
  allowedHosts: readonly string[],
  chosen: Readonly<Record<number, string>> = {},
): StagingRow[] {
  const byId = new Map(pages.map((p) => [p.id, p]));
  const byNorm = new Map(pages.map((p) => [p.liveUrlNorm, p]));
  const byPath = new Map<string, StagingPage[]>();
  for (const p of pages) {
    const path = normaliseUrl(p.liveUrlNorm);
    if (!path.ok) continue;
    byPath.set(path.url.path, [...(byPath.get(path.url.path) ?? []), p]);
  }
  // Which page each staging URL is on now, by comparison key.
  const owner = new Map<string, string>();
  for (const p of pages) {
    const k = p.stagingUrl ? stagingKey(p.stagingUrl) : null;
    if (k) owner.set(k, p.id);
  }
  const claimedUrl = new Map<string, number>();
  const claimedPage = new Map<string, number>();

  return inputs.map((input): StagingRow => {
    const stagingUrl = input.stagingUrl.trim();
    const row: StagingRow = {
      line: input.line,
      input,
      outcome: 'INVALID',
      pageId: null,
      candidates: [],
      current: null,
      stagingUrl,
      matchedBy: null,
      reason: null,
      needsTick: false,
    };
    const invalid = validStaging(stagingUrl, allowedHosts);
    if (invalid) return { ...row, reason: invalid };
    const key = stagingKey(stagingUrl)!;

    let page: StagingPage | undefined;
    const pick = chosen[input.line];
    if (pick) {
      page = byId.get(pick);
      if (!page) return { ...row, outcome: 'UNMATCHED', reason: `Unknown Page ID ${pick}.` };
      row.matchedBy = 'CHOSEN';
    } else if (input.pageId) {
      page = byId.get(input.pageId.toUpperCase());
      if (!page)
        return { ...row, outcome: 'UNMATCHED', reason: `Unknown Page ID ${input.pageId}.` };
      row.matchedBy = 'PAGE_ID';
    } else if (input.liveUrl) {
      const live = normaliseUrl(input.liveUrl);
      if (!live.ok) return { ...row, reason: `Live URL: ${live.reason}` };
      page = byNorm.get(live.url.norm);
      if (!page) return { ...row, outcome: 'UNMATCHED', reason: 'No page has this live URL.' };
      row.matchedBy = 'LIVE_URL';
    } else {
      const path = normaliseUrl(stagingUrl);
      const candidates = path.ok ? (byPath.get(path.url.path) ?? []) : [];
      if (candidates.length === 0) {
        return { ...row, outcome: 'UNMATCHED', reason: 'No page has this path. Choose the page.' };
      }
      if (candidates.length > 1) {
        return {
          ...row,
          outcome: 'AMBIGUOUS',
          candidates: candidates.map((c) => c.id).sort(),
          reason: 'Several pages have this path. Choose one.',
        };
      }
      page = candidates[0]!;
      row.matchedBy = 'PATH';
    }

    row.pageId = page.id;
    row.current = page.stagingUrl;
    const elsewhere = owner.get(key);
    if (elsewhere && elsewhere !== page.id) {
      return {
        ...row,
        outcome: 'DUPLICATE',
        reason: `This staging URL is already on ${elsewhere}.`,
      };
    }
    const earlierUrl = claimedUrl.get(key);
    if (earlierUrl !== undefined) {
      return {
        ...row,
        outcome: 'DUPLICATE',
        reason: `Line ${earlierUrl} has the same staging URL.`,
      };
    }
    const earlierPage = claimedPage.get(page.id);
    if (earlierPage !== undefined) {
      return {
        ...row,
        outcome: 'DUPLICATE',
        reason: `Line ${earlierPage} is also for ${page.id}.`,
      };
    }
    claimedUrl.set(key, input.line);
    claimedPage.set(page.id, input.line);

    if (!page.stagingUrl) return { ...row, outcome: 'NEW' };
    if (stagingKey(page.stagingUrl) === key) return { ...row, outcome: 'SAME' };
    return { ...row, outcome: 'CHANGE', needsTick: true };
  });
}

export function countStaging(rows: readonly StagingRow[]): Record<StagingOutcome, number> {
  const counts = Object.fromEntries(STAGING_OUTCOMES.map((o) => [o, 0])) as Record<
    StagingOutcome,
    number
  >;
  for (const r of rows) counts[r.outcome] += 1;
  return counts;
}
