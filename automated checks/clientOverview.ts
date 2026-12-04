// The client reviewer's overview (S4b): how far the rebranding has come, in pages only. No hours,
// no people, no internal notes, no milestone countdown, and nothing about how much the team works
// day to day or week to week (the user's call: that is internal). Pure; the API gathers the inputs.
import { portfolioAtoms } from './metrics';
import { addDays, weekStart, type IsoDate } from './calendar';
import { CHANGE_ITEM_TYPES } from './catalogue';
import type { ItemStatus, PageStatus } from './statuses';
import type { WipState } from './wip';
import type { ClientState } from './workflow';

/** Where a page stands, in the client's words, in order. */
export const CLIENT_STAGES = [
  'NOT_STARTED',
  'IN_PROGRESS',
  'IN_REVIEW',
  'APPROVED',
  'LIVE',
] as const;
export type ClientStage = (typeof CLIENT_STAGES)[number];

export const CLIENT_STAGE_LABELS: Record<ClientStage, string> = {
  NOT_STARTED: 'Not started',
  IN_PROGRESS: 'In progress',
  IN_REVIEW: 'In review',
  APPROVED: 'Approved',
  LIVE: 'Live',
};

/** The client's stage for a page status; null for pages out of scope. */
export function clientStage(status: PageStatus): ClientStage | null {
  switch (status) {
    case 'OUT_OF_SCOPE':
      return null;
    case 'NOT_STARTED':
      return 'NOT_STARTED';
    case 'IN_PROGRESS':
    case 'REWORK':
      return 'IN_PROGRESS';
    case 'AWAITING_QC1':
    case 'AWAITING_QC2':
    case 'AWAITING_APPROVAL':
      return 'IN_REVIEW';
    case 'APPROVED':
      return 'APPROVED';
    case 'RELEASED':
    case 'POST_RELEASE_VERIFIED':
      return 'LIVE';
  }
}

export interface OverviewPage {
  status: PageStatus;
  portfolio: string | null;
  clientState: ClientState;
  /** IST date every Phase-1 change was done, or null. */
  finishedOn: IsoDate | null;
  pageType: string;
  /** The page's changes by catalogue code (Phase 2 ones are ignored). */
  items: Readonly<Record<string, ItemStatus>>;
  /** Where the page stands as work in progress with the client (I111); absent = not sent. */
  wip?: WipState;
}

/** Changes by count: applicable (not N/A), done, under way (in progress or rework), to start. */
export interface ChangeCounts {
  applicable: number;
  done: number;
  inProgress: number;
  notStarted: number;
}

/** A group of pages (a portfolio, a type of page) with its pages and its changes. */
export interface OverviewGroup extends ChangeCounts {
  name: string;
  pages: number;
  /** Pages with every Phase-1 change done. */
  finished: number;
}

/** The steps a page goes through, in order; each needs a different person. */
export const CLIENT_STEPS = [
  'STARTED',
  // The client's look at the work in progress, before module changes and imagery (I111, I115).
  'WIP_SENT',
  'WIP_ANSWERED',
  'CHANGES_DONE',
  'QUALITY_CHECKED',
  'APPROVED',
  'CLIENT_APPROVED',
  'LIVE',
] as const;
export type ClientStep = (typeof CLIENT_STEPS)[number];

export const CLIENT_STEP_LABELS: Record<ClientStep, string> = {
  STARTED: 'Work started',
  WIP_SENT: 'Sent to you as work in progress',
  WIP_ANSWERED: 'Work in progress answered by you',
  CHANGES_DONE: 'All changes done',
  QUALITY_CHECKED: 'Passed quality check',
  APPROVED: 'Approved by Markivis',
  CLIENT_APPROVED: 'Approved by you',
  LIVE: 'Live',
};

const QUALITY_CHECKED: ReadonlySet<PageStatus> = new Set([
  'AWAITING_APPROVAL',
  'APPROVED',
  'RELEASED',
  'POST_RELEASE_VERIFIED',
]);
const STEP_TEST: Record<ClientStep, (p: OverviewPage) => boolean> = {
  STARTED: (p) => p.status !== 'NOT_STARTED',
  WIP_SENT: (p) => (p.wip ?? 'NONE') !== 'NONE',
  // Answered with comments (also while the changes are being made) or with "no changes".
  WIP_ANSWERED: (p) => p.wip === 'CHANGES' || p.wip === 'CHANGING' || p.wip === 'CLIENT_OK',
  CHANGES_DONE: (p) => p.finishedOn !== null,
  QUALITY_CHECKED: (p) => QUALITY_CHECKED.has(p.status),
  APPROVED: (p) => ['APPROVED', 'LIVE'].includes(clientStage(p.status)!),
  CLIENT_APPROVED: (p) => p.clientState === 'APPROVED',
  LIVE: (p) => clientStage(p.status) === 'LIVE',
};

const PHASE1_CHANGES = CHANGE_ITEM_TYPES.filter((t) => t.phase !== 'P2');
const noCounts = (): ChangeCounts => ({ applicable: 0, done: 0, inProgress: 0, notStarted: 0 });
function addChange(into: ChangeCounts, status: ItemStatus | undefined) {
  if (status === undefined || status === 'NA') return;
  into.applicable += 1;
  if (status === 'DONE') into.done += 1;
  else if (status === 'NOT_STARTED') into.notStarted += 1;
  else into.inProgress += 1;
}

export interface ClientOverview {
  totals: {
    pages: number;
    /** Pages with any change started (a status count, not a pace). */
    started: number;
    /** Pages with every Phase-1 change done. */
    finished: number;
    approved: number;
    live: number;
    /** Approved by Markivis, waiting for the client's decision. */
    waitingForYou: number;
    /** Sent as work in progress and not answered yet (I111). */
    wipForYou: number;
  };
  stages: { stage: ClientStage; count: number }[];
  approvals: { state: ClientState; count: number }[];
  /** Largest first; pages without a portfolio last. A shared page counts under each. */
  portfolios: OverviewGroup[];
  /** Types of page, largest first. */
  types: OverviewGroup[];
  /** Every Phase-1 change on every page, counted once (the same figure the team sees). */
  completion: ChangeCounts;
  /** Per Phase-1 change, in the catalogue's order: the pages it applies to and where they stand. */
  changes: ({ code: string; name: string } & ChangeCounts)[];
  /** Pages that have reached each step, in order. */
  steps: { step: ClientStep; count: number }[];
  /** Pages finished, one row per week (Mondays) from the first finished page up to this week. */
  weeks: { week: IsoDate; finished: number; finishedToDate: number }[];
}

const NO_PORTFOLIO = 'No portfolio';

/** Weeks start on Monday (IST dates). Out-of-scope pages are left out everywhere. */
export function clientOverview(allPages: readonly OverviewPage[], today: IsoDate): ClientOverview {
  const pages = allPages.filter((p) => clientStage(p.status) !== null);
  const stageCount = new Map<ClientStage, number>(CLIENT_STAGES.map((s) => [s, 0]));
  const approvalCount = new Map<ClientState, number>(
    (['NOT_READY', 'WAITING', 'APPROVED', 'CHANGES_REQUESTED'] as const).map((s) => [s, 0]),
  );
  const byPortfolio = new Map<string, OverviewGroup>();
  const byType = new Map<string, OverviewGroup>();
  const group = (map: Map<string, OverviewGroup>, name: string) => {
    let row = map.get(name);
    if (!row) map.set(name, (row = { name, pages: 0, finished: 0, ...noCounts() }));
    return row;
  };
  const completion = noCounts();
  const byChange = new Map(PHASE1_CHANGES.map((t) => [t.code, noCounts()]));
  for (const p of pages) {
    const stage = clientStage(p.status)!;
    stageCount.set(stage, stageCount.get(stage)! + 1);
    approvalCount.set(p.clientState, approvalCount.get(p.clientState)! + 1);
    // A shared page ("Network; Cloud") counts under each of its portfolios.
    const atoms = portfolioAtoms(p.portfolio);
    const groups = [
      ...(atoms.length ? atoms : [NO_PORTFOLIO]).map((name) => group(byPortfolio, name)),
      group(byType, p.pageType),
    ];
    for (const g of groups) {
      g.pages += 1;
      if (p.finishedOn) g.finished += 1;
    }
    for (const t of PHASE1_CHANGES) {
      const status = p.items[t.code];
      for (const counts of [completion, byChange.get(t.code)!, ...groups])
        addChange(counts, status);
    }
  }

  // Timeline of results: pages finished, by week.
  const thisWeek = weekStart(today);
  const firstDates = pages
    .flatMap((p) => p.finishedOn ?? [])
    .filter((d) => d <= today)
    .sort();
  const firstWeek = firstDates.length ? weekStart(firstDates[0]!) : thisWeek;
  const finishedByWeek = new Map<IsoDate, number>();
  for (const p of pages) {
    if (!p.finishedOn || p.finishedOn > today) continue;
    const week = weekStart(p.finishedOn);
    finishedByWeek.set(week, (finishedByWeek.get(week) ?? 0) + 1);
  }
  const weeks: ClientOverview['weeks'] = [];
  let toDate = 0;
  for (let week = firstWeek; week <= thisWeek; week = addDays(week, 7)) {
    const finished = finishedByWeek.get(week) ?? 0;
    toDate += finished;
    weeks.push({ week, finished, finishedToDate: toDate });
  }

  const count = (test: (p: OverviewPage) => boolean) => pages.filter(test).length;
  return {
    totals: {
      pages: pages.length,
      started: count((p) => p.status !== 'NOT_STARTED'),
      finished: count((p) => p.finishedOn !== null),
      approved: count((p) => ['APPROVED', 'LIVE'].includes(clientStage(p.status)!)),
      live: stageCount.get('LIVE')!,
      waitingForYou: approvalCount.get('WAITING')!,
      wipForYou: count((p) => p.wip === 'WITH_CLIENT'),
    },
    stages: CLIENT_STAGES.map((stage) => ({ stage, count: stageCount.get(stage)! })),
    approvals: [...approvalCount].map(([state, n]) => ({ state, count: n })),
    portfolios: [...byPortfolio.values()].sort(
      (a, b) =>
        Number(a.name === NO_PORTFOLIO) - Number(b.name === NO_PORTFOLIO) ||
        b.pages - a.pages ||
        a.name.localeCompare(b.name),
    ),
    types: [...byType.values()].sort((a, b) => b.pages - a.pages || a.name.localeCompare(b.name)),
    completion,
    changes: PHASE1_CHANGES.map((t) => ({ code: t.code, name: t.name, ...byChange.get(t.code)! })),
    steps: CLIENT_STEPS.map((step) => ({ step, count: count(STEP_TEST[step]) })),
    weeks,
  };
}
