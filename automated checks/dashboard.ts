// Dashboard and report rules (PRD §3.1, §8, C34). The dashboard and the page inventory filter
// pages with the same `pageQueryTest`, so every number and its click-through list are the same
// set by construction (FR-A.3, §8.6).
import {
  addWorkingDays,
  availableHoursBetween,
  countWorkingDays,
  isWorkingDay,
  addDays,
  type Holidays,
  type IsoDate,
} from './calendar';
import { METRICS, portfolioKeys, type MetricKey, type PageSummary } from './metrics';
import type { PageFlag, PageStatus } from './statuses';

/** A page as the inventory and dashboard see it: metrics fields plus what search looks at. */
export interface QueryablePage extends PageSummary {
  pageName: string;
  liveUrl: string;
  stagingUrl: string | null;
  previewUrl: string | null;
}

/** Filters shared by the dashboard, its click-throughs and the inventory (FR-A.2, FR-B.1). */
export interface PageQuery {
  q?: string;
  metric?: MetricKey;
  status?: PageStatus;
  flag?: PageFlag;
  /** A user id, or 'none' for unassigned. */
  assignee?: number | 'none';
  /** A portfolio, or '(non-product)' for pages without one. */
  portfolio?: string;
  pageType?: string;
}

export const NO_PORTFOLIO = '(non-product)';

/** Case-insensitive partial match on ID, name and every URL; surrounding spaces ignored (FR-B.2). */
export function matchesSearch(p: QueryablePage, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return [p.id, p.pageName, p.liveUrl, p.stagingUrl, p.previewUrl].some((v) =>
    v?.toLowerCase().includes(q),
  );
}

export function pageQueryTest(query: PageQuery): (p: QueryablePage) => boolean {
  const metric = query.metric ? METRICS[query.metric].test : null;
  return (p) =>
    (!query.q || matchesSearch(p, query.q)) &&
    (!metric || metric(p)) &&
    (!query.status || p.status === query.status) &&
    (!query.flag || p.flags.includes(query.flag)) &&
    (query.assignee === undefined ||
      (query.assignee === 'none' ? p.assigneeId === null : p.assigneeId === query.assignee)) &&
    (!query.portfolio || portfolioKeys(p).includes(query.portfolio)) &&
    (!query.pageType || p.pageType === query.pageType);
}

const METRIC_KEYS = new Set(Object.keys(METRICS));

/** Reads a query from URL search parameters; unknown values are ignored. */
export function pageQueryFromParams(params: { get(name: string): string | null }): PageQuery {
  const q: PageQuery = {};
  const text = params.get('q');
  if (text) q.q = text;
  const metric = params.get('metric');
  if (metric && METRIC_KEYS.has(metric)) q.metric = metric as MetricKey;
  const status = params.get('status');
  if (status) q.status = status as PageStatus;
  const flag = params.get('flag');
  if (flag) q.flag = flag as PageFlag;
  const assignee = params.get('assignee');
  if (assignee === 'none') q.assignee = 'none';
  else if (assignee && /^\d+$/.test(assignee)) q.assignee = Number(assignee);
  const portfolio = params.get('portfolio');
  if (portfolio) q.portfolio = portfolio;
  const type = params.get('type');
  if (type) q.pageType = type;
  return q;
}

/** The URL search string for a query, so a dashboard number links to its inventory view. */
export function pageQueryToParams(query: PageQuery): string {
  const p = new URLSearchParams();
  if (query.q) p.set('q', query.q);
  if (query.metric) p.set('metric', query.metric);
  if (query.status) p.set('status', query.status);
  if (query.flag) p.set('flag', query.flag);
  if (query.assignee !== undefined) p.set('assignee', String(query.assignee));
  if (query.portfolio) p.set('portfolio', query.portfolio);
  if (query.pageType) p.set('type', query.pageType);
  return p.toString();
}

// ---------------------------------------------------------------- phase windows (PRD §9.1)

export interface PhaseWindow {
  phase: 'P1A' | 'P1B' | 'P2';
  /** Last day of the window. */
  end: IsoDate;
}

/**
 * The planning window that `today` falls in: Phase 1A until the day before design inputs,
 * Phase 1B until go-live minus 6 working days, then Phase 2 until the cut-off.
 */
export function currentPhaseWindow(
  today: IsoDate,
  milestones: { designInputs: IsoDate; goLive: IsoDate; cutoff: IsoDate },
  holidays: Holidays,
  /** Phase 1B ends this many working days before go-live (setting p1b_window_end_offset_wd). */
  p1bEndOffsetWd = 6,
): PhaseWindow {
  const p1aEnd = addDays(milestones.designInputs, -1);
  if (today <= p1aEnd) return { phase: 'P1A', end: p1aEnd };
  const p1bEnd = addWorkingDays(milestones.goLive, -p1bEndOffsetWd, holidays);
  if (today <= p1bEnd) return { phase: 'P1B', end: p1bEnd };
  return { phase: 'P2', end: milestones.cutoff };
}

export interface WorkloadInput {
  userId: number;
  name: string;
  dailyHours: number;
  hoursConfirmed: boolean;
  /** Leave date → hours off (null = whole day). */
  leave: ReadonlyMap<IsoDate, number | null>;
  remainingMin: number;
  unestimatedItems: number;
}

export interface WorkloadRow extends WorkloadInput {
  capacityMin: number;
  /** remaining ÷ capacity × 100; null when there is no capacity left. */
  utilisationPct: number | null;
}

/** Remaining estimated work against capacity from today to the end of the window (PRD §8.3). */
export function workload(
  rows: readonly WorkloadInput[],
  today: IsoDate,
  end: IsoDate,
  holidays: Holidays,
): WorkloadRow[] {
  return rows.map((r) => {
    const capacityMin = Math.round(
      availableHoursBetween(today, end, r.dailyHours, holidays, r.leave) * 60,
    );
    return {
      ...r,
      capacityMin,
      utilisationPct: capacityMin === 0 ? null : Math.round((r.remainingMin / capacityMin) * 100),
    };
  });
}

// ---------------------------------------------------------------- estimate vs actual (§8.3)

export interface ItemTime {
  typeCode: string;
  implementerId: number | null;
  estimateMin: number | null;
  loggedMin: number;
}

export interface EstimateVsActual {
  key: string;
  /** Items with time logged (and an estimate): the sample size. */
  n: number;
  estimateMin: number;
  loggedMin: number;
}

/** Plan estimate vs logged time, only for items with time logged and an estimate (C30). */
export function estimateVsActual(
  items: readonly ItemTime[],
  keyOf: (i: ItemTime) => string | null,
): EstimateVsActual[] {
  const groups = new Map<string, EstimateVsActual>();
  for (const i of items) {
    if (i.loggedMin <= 0 || i.estimateMin === null) continue;
    const key = keyOf(i);
    if (key === null) continue;
    const g = groups.get(key) ?? { key, n: 0, estimateMin: 0, loggedMin: 0 };
    g.n += 1;
    g.estimateMin += i.estimateMin;
    g.loggedMin += i.loggedMin;
    groups.set(key, g);
  }
  return [...groups.values()].sort((a, b) => a.key.localeCompare(b.key));
}

// ---------------------------------------------------------------- burndown (§8.5, C34)

export interface Snapshot {
  date: IsoDate;
  remainingMin: number;
}

export interface Burndown {
  points: { date: IsoDate; remainingMin: number | null; idealMin: number }[];
  /** Team capacity per working day, in minutes. */
  dailyCapacityMin: number;
  projectedFinish: IsoDate | null;
  /** 'burn' = from the average daily burn over the last 10 WD; 'capacity' = not enough history. */
  projectionBasis: 'burn' | 'capacity' | null;
  remainingMin: number | null;
  goLive: IsoDate;
}

const BURN_WINDOW_WD = 10;

export function burndown(
  snapshots: readonly Snapshot[],
  goLive: IsoDate,
  dailyCapacityMin: number,
  holidays: Holidays,
): Burndown {
  const sorted = [...snapshots].sort((a, b) => a.date.localeCompare(b.date));
  const first = sorted[0];
  const last = sorted[sorted.length - 1];
  if (!first || !last) {
    return {
      points: [],
      dailyCapacityMin,
      projectedFinish: null,
      projectionBasis: null,
      remainingMin: null,
      goLive,
    };
  }

  // Ideal: a straight line over working days from the first snapshot to zero at go-live.
  const totalWd = Math.max(1, countWorkingDays(first.date, goLive, holidays) - 1);
  const byDate = new Map(sorted.map((s) => [s.date, s.remainingMin]));
  const points: Burndown['points'] = [];
  let wd = 0;
  for (let d = first.date; d <= goLive; d = addDays(d, 1)) {
    if (!isWorkingDay(d, holidays) && !byDate.has(d)) continue;
    const ideal = Math.max(0, Math.round(first.remainingMin * (1 - wd / totalWd)));
    points.push({ date: d, remainingMin: byDate.get(d) ?? null, idealMin: ideal });
    if (isWorkingDay(d, holidays)) wd += 1;
  }

  // Projection: average daily burn over the last 10 working days of snapshots.
  const recent = sorted.filter(
    (s) => countWorkingDays(s.date, last.date, holidays) <= BURN_WINDOW_WD + 1,
  );
  const start = recent[0]!;
  const spanWd = countWorkingDays(start.date, last.date, holidays) - 1;
  const burn = spanWd > 0 ? (start.remainingMin - last.remainingMin) / spanWd : 0;
  let basis: Burndown['projectionBasis'] = 'burn';
  let perDay = burn;
  if (!(burn > 0)) {
    basis = 'capacity';
    perDay = dailyCapacityMin;
  }
  const projectedFinish =
    last.remainingMin <= 0
      ? last.date
      : perDay > 0
        ? addWorkingDays(last.date, Math.ceil(last.remainingMin / perDay), holidays)
        : null;
  return {
    points,
    dailyCapacityMin,
    projectedFinish,
    projectionBasis: projectedFinish ? basis : null,
    remainingMin: last.remainingMin,
    goLive,
  };
}
