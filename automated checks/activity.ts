// Activity metrics (PRD §8.4, FR-F.3) and corrections (C35). Pure: the API loads the rows for a
// date range and these functions count them. A page is counted once per metric, however many
// activities it has; a corrected entry counts with its latest correction.
import { addDays, todayIn, weekStart, type IsoDate } from './calendar';
import type { QcResult, QcStage } from './statuses';

/** Activity types that mean someone worked on a page (for "unique pages worked on"). */
export const WORK_ACTIVITY_TYPES = [
  'ITEM_STATUS',
  'ITEM_NA',
  'TIME_LOG',
  'BUNDLE_SUBMITTED',
  'NOTE',
] as const;

/** Entries their author (or an admin) may correct. QC results and approvals are corrected apart. */
export const CORRECTABLE_ACTIVITY_TYPES = WORK_ACTIVITY_TYPES;

/** Fields a correction may change. The status change itself is never rewritten. */
export const CORRECTABLE_FIELDS = [
  'summary',
  'notes',
  'minutesSpent',
  'nextAction',
  'actionOwnerId',
  'actionDue',
] as const;
export type CorrectableField = (typeof CORRECTABLE_FIELDS)[number];

export interface ActivityRow {
  id: number;
  at: Date;
  actorId: number;
  pageId: string | null;
  type: string;
  minutesSpent: number | null;
  /** Set on a CORRECTION: the id of the entry it corrects (always the original). */
  correctsId: number | null;
  summary?: string | null;
  notes?: string | null;
  nextAction?: string | null;
  actionOwnerId?: number | null;
  actionDue?: string | null;
}

/**
 * Each original entry as it now reads: the latest correction's values replace the original's.
 * Corrections themselves are folded in and not returned separately.
 */
export function effectiveActivity<T extends ActivityRow>(
  rows: readonly T[],
): (T & { corrected: boolean })[] {
  const latest = new Map<number, T>();
  for (const r of rows) {
    if (r.type !== 'CORRECTION' || r.correctsId === null) continue;
    const prev = latest.get(r.correctsId);
    if (!prev || prev.at < r.at || (prev.at.getTime() === r.at.getTime() && prev.id < r.id)) {
      latest.set(r.correctsId, r);
    }
  }
  return rows
    .filter((r) => r.type !== 'CORRECTION')
    .map((r) => {
      const c = latest.get(r.id);
      if (!c) return { ...r, corrected: false };
      const merged = { ...r, corrected: true };
      for (const f of CORRECTABLE_FIELDS) {
        if (c[f] !== undefined) (merged as unknown as Record<string, unknown>)[f] = c[f];
      }
      return merged;
    });
}

export interface ReviewRow {
  createdAt: Date;
  pageId: string;
  stage: QcStage;
  result: QcResult;
  /** Superseded by an admin correction (C35): not counted. */
  superseded: boolean;
}

export interface BlockerRow {
  raisedAt: Date;
  resolvedAt: Date | null;
}

export interface ActivityMetrics {
  pagesWorked: number;
  pagesCompleted: number;
  qcPasses: Record<QcStage, number>;
  pagesReturned: number;
  blockersRaised: number;
  blockersResolved: number;
  minutesLogged: number;
}

export interface MetricsInput {
  activities: readonly ActivityRow[];
  reviews: readonly ReviewRow[];
  blockers: readonly BlockerRow[];
  /** Phase-1 implementation-complete time per page (PRD §6.3). */
  implComplete: readonly { pageId: string; at: Date }[];
}

const WORK = new Set<string>(WORK_ACTIVITY_TYPES);

/** Counts for the IST (or `timeZone`) dates from `from` to `to`, both included. */
export function activityMetrics(
  input: MetricsInput,
  from: IsoDate,
  to: IsoDate,
  timeZone = 'Asia/Kolkata',
): ActivityMetrics {
  const inRange = (d: Date) => {
    const day = todayIn(d, timeZone);
    return day >= from && day <= to;
  };
  const worked = new Set<string>();
  let minutesLogged = 0;
  for (const a of effectiveActivity(input.activities)) {
    if (!inRange(a.at)) continue;
    if (WORK.has(a.type) && a.pageId) worked.add(a.pageId);
    minutesLogged += a.minutesSpent ?? 0;
  }
  const reviews = input.reviews.filter((r) => !r.superseded && inRange(r.createdAt));
  return {
    pagesWorked: worked.size,
    pagesCompleted: new Set(input.implComplete.filter((c) => inRange(c.at)).map((c) => c.pageId))
      .size,
    qcPasses: {
      QC1: reviews.filter((r) => r.result === 'PASS' && r.stage === 'QC1').length,
      QC2: reviews.filter((r) => r.result === 'PASS' && r.stage === 'QC2').length,
    },
    pagesReturned: new Set(reviews.filter((r) => r.result === 'FAIL').map((r) => r.pageId)).size,
    blockersRaised: input.blockers.filter((b) => inRange(b.raisedAt)).length,
    blockersResolved: input.blockers.filter((b) => b.resolvedAt && inRange(b.resolvedAt)).length,
    minutesLogged,
  };
}

/** Monday-to-Sunday week containing `date` (PRD §8.4). */
export function weekOf(date: IsoDate): { from: IsoDate; to: IsoDate } {
  const from = weekStart(date);
  return { from, to: addDays(from, 6) };
}

/** Metrics for the day, the week around it, and each day of that week. */
export function activitySummary(input: MetricsInput, date: IsoDate, timeZone = 'Asia/Kolkata') {
  const week = weekOf(date);
  const days = Array.from({ length: 7 }, (_, i) => addDays(week.from, i));
  return {
    date,
    week,
    day: activityMetrics(input, date, date, timeZone),
    weekTotals: activityMetrics(input, week.from, week.to, timeZone),
    days: days.map((d) => ({ date: d, ...activityMetrics(input, d, d, timeZone) })),
  };
}
