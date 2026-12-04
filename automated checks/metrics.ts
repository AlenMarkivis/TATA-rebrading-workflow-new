// Dashboard metrics (PRD §8). Every page count is defined as a predicate, and the count is the
// number of pages that satisfy it, so a metric and its click-through list always agree (§8.6).
import type { BundleCode } from './catalogue';
import type { BundleState, PageFlag, PageStatus } from './statuses';
import type { WipState } from './wip';

/** What metrics need from a page: the derived cache columns plus a few identity fields. */
export interface PageSummary {
  id: string;
  status: PageStatus;
  flags: readonly PageFlag[];
  bundleStates: Partial<Record<BundleCode, BundleState>>;
  portfolio: string | null;
  pageType: string;
  assigneeId: number | null;
  p1EstimatedMin: number;
  p1DoneMin: number;
  unestimatedItems: number;
  p1ImplCompleteAt: Date | null;
  /**
   * The page's Phase-1 changes by count: applicable (not N/A), done and in progress. Optional so
   * older callers and fixtures still type-check; `completion()` treats a missing value as none.
   */
  p1Items?: ItemCounts;
  /** Where the page stands as work in progress with the client (I111); absent = not sent. */
  wip?: WipState;
}

export interface ItemCounts {
  applicable: number;
  done: number;
  inProgress: number;
}

/** Funnel stages in pipeline order (PRD §8.1); together they cover every in-scope page once. */
export const FUNNEL: readonly Exclude<PageStatus, 'OUT_OF_SCOPE'>[] = [
  'NOT_STARTED',
  'IN_PROGRESS',
  'AWAITING_QC1',
  'AWAITING_QC2',
  'REWORK',
  'AWAITING_APPROVAL',
  'APPROVED',
  'RELEASED',
  'POST_RELEASE_VERIFIED',
];

const RELEASE_READY: ReadonlySet<PageStatus> = new Set([
  'AWAITING_APPROVAL',
  'APPROVED',
  'RELEASED',
  'POST_RELEASE_VERIFIED',
]);
const APPROVED: ReadonlySet<PageStatus> = new Set([
  'APPROVED',
  'RELEASED',
  'POST_RELEASE_VERIFIED',
]);
const RELEASED: ReadonlySet<PageStatus> = new Set(['RELEASED', 'POST_RELEASE_VERIFIED']);

const inScope = (p: PageSummary) => p.status !== 'OUT_OF_SCOPE';
const flagged = (flag: PageFlag) => (p: PageSummary) => inScope(p) && p.flags.includes(flag);
const anyBundle = (state: BundleState) => (p: PageSummary) =>
  inScope(p) && Object.values(p.bundleStates).includes(state);

// ---------------------------------------------------------------- WIP and the two QC-2s (I111)

/**
 * Where a page is between its two QC-2s (I115): from the early QC-2 of the work in progress,
 * through the client's look, to the overall QC-2. In order, and a page is in one at most:
 * before the WIP check is due, and once the overall QC-2 has passed, it is in none.
 */
export const WIP_STAGES = [
  'WIP_QC2',
  'TO_SEND',
  'WITH_CLIENT',
  'CHANGES',
  'CHANGING',
  'ANSWERED',
  'FINAL_QC2',
] as const;
export type WipStage = (typeof WIP_STAGES)[number];

export const WIP_STAGE_LABELS: Record<WipStage, string> = {
  WIP_QC2: 'Awaiting WIP QC-2',
  TO_SEND: 'WIP QC-2 passed, not sent yet',
  WITH_CLIENT: 'With the client, not answered',
  CHANGES: 'Client asked for changes',
  CHANGING: 'Changes being made',
  ANSWERED: 'Client done: module changes and imagery',
  FINAL_QC2: 'Awaiting final QC-2',
};

export function wipStage(p: PageSummary): WipStage | null {
  if (!inScope(p) || RELEASE_READY.has(p.status)) return null;
  if (p.bundleStates.B2 === 'AWAITING_QC2') return 'FINAL_QC2';
  const check = p.bundleStates.BW;
  if (check === 'AWAITING_QC2') return 'WIP_QC2';
  const wip = p.wip ?? 'NONE';
  // Changes sent back by a QC-2 reviewer are being made, whoever asked for them.
  if (check === 'REWORK' || (check === 'NOT_READY' && wip === 'CHANGING')) return 'CHANGING';
  if (check !== 'PASSED') return null;
  // Passed and never sent, or passed again after changes were sent back: it waits to be sent.
  if (wip === 'NONE' || wip === 'CHANGING') return 'TO_SEND';
  if (wip === 'WITH_CLIENT') return 'WITH_CLIENT';
  if (wip === 'CHANGES') return 'CHANGES';
  return 'ANSWERED';
}
const atWipStage = (stage: WipStage) => (p: PageSummary) => wipStage(p) === stage;
/** The WIP check has passed on its current attempt (it stays passed to the end). */
const wipChecked = (p: PageSummary) => inScope(p) && p.bundleStates.BW === 'PASSED';
/** Sent to the client as work in progress at least once. */
const wipSent = (p: PageSummary) => inScope(p) && (p.wip ?? 'NONE') !== 'NONE';
/** The client has answered the last round: with comments, or with "no changes". */
const wipAnswered = (p: PageSummary) =>
  inScope(p) && (p.wip === 'CHANGES' || p.wip === 'CHANGING' || p.wip === 'CLIENT_OK');

/** Cumulative milestones and overlay flags (PRD §8.2). These overlap, unlike the funnel. */
export const METRICS = {
  inScope: { label: 'Pages in scope', test: inScope },
  outOfScope: { label: 'Out of scope', test: (p: PageSummary) => !inScope(p) },
  implComplete: {
    label: 'Phase-1 implementation complete',
    test: (p: PageSummary) => inScope(p) && p.p1ImplCompleteAt !== null,
  },
  releaseReady: {
    label: 'QC-2 passed on all Phase-1 bundles',
    test: (p: PageSummary) => RELEASE_READY.has(p.status),
  },
  approved: { label: 'Approved for release', test: (p: PageSummary) => APPROVED.has(p.status) },
  released: { label: 'Released', test: (p: PageSummary) => RELEASED.has(p.status) },
  blocked: { label: 'Blocked', test: flagged('BLOCKED') },
  overdue: { label: 'Overdue', test: flagged('OVERDUE') },
  dueSoon: { label: 'Due soon', test: flagged('DUE_SOON') },
  waitingForDesign: { label: 'Waiting for design inputs', test: flagged('GATED_DESIGN') },
  waitingForNpd: { label: 'Waiting for NPD or agency inputs', test: flagged('GATED_NPD') },
  toVerify: { label: 'Page may not exist', test: flagged('VERIFY') },
  noStagingUrl: { label: 'No staging URL', test: flagged('NO_STAGING') },
  reworkOpen: { label: 'Rework open', test: anyBundle('REWORK') },
  awaitingQc1: { label: 'Has a bundle awaiting QC-1', test: anyBundle('AWAITING_QC1') },
  awaitingQc2: { label: 'Has a bundle awaiting QC-2', test: anyBundle('AWAITING_QC2') },
  // The two QC-2s and the client's look at the work in progress between them (I111, I115).
  wipQc2Passed: { label: 'Passed WIP QC-2', test: wipChecked },
  wipSent: { label: 'Sent to the client as WIP', test: wipSent },
  wipAnswered: { label: 'WIP answered by the client', test: wipAnswered },
  wipAwaitingQc2: { label: WIP_STAGE_LABELS.WIP_QC2, test: atWipStage('WIP_QC2') },
  wipToSend: { label: WIP_STAGE_LABELS.TO_SEND, test: atWipStage('TO_SEND') },
  wipWithClient: { label: WIP_STAGE_LABELS.WITH_CLIENT, test: atWipStage('WITH_CLIENT') },
  wipChangesAsked: { label: WIP_STAGE_LABELS.CHANGES, test: atWipStage('CHANGES') },
  wipChanging: { label: WIP_STAGE_LABELS.CHANGING, test: atWipStage('CHANGING') },
  wipClientDone: { label: WIP_STAGE_LABELS.ANSWERED, test: atWipStage('ANSWERED') },
  finalAwaitingQc2: { label: WIP_STAGE_LABELS.FINAL_QC2, test: atWipStage('FINAL_QC2') },
  unassigned: {
    label: 'Unassigned',
    test: (p: PageSummary) => inScope(p) && !RELEASED.has(p.status) && p.assigneeId === null,
  },
} as const satisfies Record<string, { label: string; test: (p: PageSummary) => boolean }>;

export type MetricKey = keyof typeof METRICS;

/** A dashboard number or its click-through: one metric, or one funnel stage. */
export type PageFilter = { metric: MetricKey } | { status: PageStatus };

export function filterTest(filter: PageFilter): (p: PageSummary) => boolean {
  if ('metric' in filter) return METRICS[filter.metric].test;
  return (p) => p.status === filter.status;
}

/** The pages behind a dashboard number (click-through, FR-A.3). */
export function filterPages<T extends PageSummary>(pages: readonly T[], filter: PageFilter): T[] {
  return pages.filter(filterTest(filter));
}

export function countMetrics(pages: readonly PageSummary[]): Record<MetricKey, number> {
  const counts = Object.fromEntries(Object.keys(METRICS).map((k) => [k, 0])) as Record<
    MetricKey,
    number
  >;
  for (const p of pages) {
    for (const key of Object.keys(METRICS) as MetricKey[]) {
      if (METRICS[key].test(p)) counts[key]++;
    }
  }
  return counts;
}

/** Exclusive status funnel (PRD §8.1): every in-scope page in exactly one stage. */
export function funnel(pages: readonly PageSummary[]): Record<(typeof FUNNEL)[number], number> {
  const counts = Object.fromEntries(FUNNEL.map((s) => [s, 0])) as Record<
    (typeof FUNNEL)[number],
    number
  >;
  for (const p of pages) if (p.status !== 'OUT_OF_SCOPE') counts[p.status]++;
  return counts;
}

/** The metric that counts the pages at each stage, so a number opens the pages it counts. */
export const WIP_STAGE_METRIC = {
  WIP_QC2: 'wipAwaitingQc2',
  TO_SEND: 'wipToSend',
  WITH_CLIENT: 'wipWithClient',
  CHANGES: 'wipChangesAsked',
  CHANGING: 'wipChanging',
  ANSWERED: 'wipClientDone',
  FINAL_QC2: 'finalAwaitingQc2',
} as const satisfies Record<WipStage, MetricKey>;

/** Bundle-level QC queue (PRD §8.2): counts bundles, not pages, and is labelled as such. */
export function qcQueue(pages: readonly PageSummary[]) {
  let awaitingQc1 = 0;
  let awaitingQc2 = 0;
  for (const p of pages) {
    if (!inScope(p)) continue;
    for (const s of Object.values(p.bundleStates)) {
      if (s === 'AWAITING_QC1') awaitingQc1++;
      else if (s === 'AWAITING_QC2') awaitingQc2++;
    }
  }
  return { awaitingQc1, awaitingQc2 };
}

export interface Progress {
  /** Done estimated hours ÷ all estimated hours, 0–100; null when nothing is estimated. */
  implementationPct: number | null;
  estimatedMin: number;
  doneMin: number;
  /** Open items with no estimate: not weighted, reported alongside the percentage. */
  unestimatedItems: number;
  /** Implementation-complete pages ÷ in-scope pages, 0–100; null when no pages are in scope. */
  pagesCompletePct: number | null;
  /** Release-ready pages ÷ in-scope pages, 0–100; null when no pages are in scope. */
  releaseReadyPct: number | null;
}

const pct = (part: number, whole: number) => (whole === 0 ? null : (part / whole) * 100);

/** Progress percentages (PRD §8.3). */
export function progress(pages: readonly PageSummary[]): Progress {
  const scoped = pages.filter(inScope);
  const estimatedMin = scoped.reduce((n, p) => n + p.p1EstimatedMin, 0);
  const doneMin = scoped.reduce((n, p) => n + p.p1DoneMin, 0);
  return {
    implementationPct: pct(doneMin, estimatedMin),
    estimatedMin,
    doneMin,
    unestimatedItems: scoped.reduce((n, p) => n + p.unestimatedItems, 0),
    pagesCompletePct: pct(scoped.filter(METRICS.implComplete.test).length, scoped.length),
    releaseReadyPct: pct(scoped.filter(METRICS.releaseReady.test).length, scoped.length),
  };
}

export interface Completion extends ItemCounts {
  /** Applicable changes neither done nor in progress. */
  notStarted: number;
  /** Done ÷ applicable, 0–100; null when nothing is applicable. */
  donePct: number | null;
  /** Done or in progress ÷ applicable, 0–100; null when nothing is applicable. */
  startedPct: number | null;
}

/**
 * Completion by change count over the in-scope pages (Amit, 5 Nov 2026): every Phase-1 change
 * counts once when done, so work shows as it happens even while the page as a whole waits for
 * QC, the client or a colleague. Unweighted by estimate, unlike `progress().implementationPct`.
 */
export function completion(pages: readonly PageSummary[]): Completion {
  let applicable = 0;
  let done = 0;
  let inProgress = 0;
  for (const p of pages) {
    if (!inScope(p) || !p.p1Items) continue;
    applicable += p.p1Items.applicable;
    done += p.p1Items.done;
    inProgress += p.p1Items.inProgress;
  }
  return {
    applicable,
    done,
    inProgress,
    notStarted: Math.max(0, applicable - done - inProgress),
    donePct: pct(done, applicable),
    startedPct: pct(done + inProgress, applicable),
  };
}

export interface GroupMetrics {
  key: string;
  pages: number;
  counts: Record<MetricKey, number>;
  funnel: Record<(typeof FUNNEL)[number], number>;
  progress: Progress;
  completion: Completion;
}

/** Metrics per portfolio, contributor, page type, … (PRD §8.3), sorted by key. */
export function groupMetrics<T extends PageSummary>(
  pages: readonly T[],
  /** One key, or several when a page belongs to more than one group (shared portfolios). */
  keyOf: (p: T) => string | readonly string[],
): GroupMetrics[] {
  const groups = new Map<string, T[]>();
  for (const p of pages) {
    const keys = keyOf(p);
    for (const k of typeof keys === 'string' ? [keys] : keys) {
      const list = groups.get(k);
      if (list) list.push(p);
      else groups.set(k, [p]);
    }
  }
  return [...groups.entries()]
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, list]) => ({
      key,
      pages: list.length,
      counts: countMetrics(list),
      funnel: funnel(list),
      progress: progress(list),
      completion: completion(list),
    }));
}

/** Portfolio key used in groupings; pages without one are grouped together (PRD §8.3). */
export const portfolioKey = (p: Pick<PageSummary, 'portfolio'>) => p.portfolio ?? '(non-product)';

/**
 * Every portfolio a page belongs to, for groupings and filters: a shared page ("Network; Cloud")
 * is listed under each; a page without one under '(non-product)'.
 */
export function portfolioKeys(p: Pick<PageSummary, 'portfolio'>): string[] {
  const atoms = portfolioAtoms(p.portfolio);
  return atoms.length ? atoms : ['(non-product)'];
}

/** The portfolios named in a value such as "Network; Cloud", each once, trimmed. */
export function portfolioAtoms(portfolio: string | null | undefined): string[] {
  if (!portfolio) return [];
  return [
    ...new Set(
      portfolio
        .split(/[;,/]/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  ];
}
