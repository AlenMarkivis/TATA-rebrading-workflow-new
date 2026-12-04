// Workload planner (PRD §3.4, §9.3, §9.4). Pure and deterministic: the same inputs always give
// the same plan. It proposes; nothing is assigned until a person approves (FR-D.2, FR-D.8).
// It optimises for finishing on time, not for equal page counts.
import {
  addWorkingDays,
  availableHours,
  countWorkingDays,
  isWorkingDay,
  addDays,
  shortDate,
  type Holidays,
  type IsoDate,
} from './calendar';
import { NO_PORTFOLIO } from './dashboard';
import { portfolioAtoms } from './metrics';

export interface PlannerPerson {
  id: number;
  name: string;
  dailyHours: number;
  hoursConfirmed: boolean;
  /** Leave date → hours off (null = whole day). */
  leave: ReadonlyMap<IsoDate, number | null>;
  /** Can take a share of the QC-2 reserve. */
  qc2: boolean;
  /** Open estimated work already assigned to them in this window, in minutes. */
  currentLoadMin: number;
  /** Pages they already hold in the window. */
  currentPages: number;
  /** Portfolios of the pages they already hold (fewer context switches). */
  portfolios: readonly string[];
}

export interface PlannerPage {
  id: string;
  name: string;
  portfolio: string | null;
  /** Admin-set order within the planner; lower first. */
  priorityRank: number | null;
  baselineStart: IsoDate | null;
  baselineDue: IsoDate | null;
  /** Planned due date for the window's phase, if one is set. */
  dueDate: IsoDate | null;
  /** Estimated minutes of the window's open items that can start now. */
  estimateMin: number;
  /** How many of those items have an estimate (a plan estimate of 0 min still counts). */
  estimatedItems: number;
  /** Open items in the window with no estimate (never counted as zero). */
  unestimatedItems: number;
  /** Open items in the window waiting for a closed gate, and why. */
  gatedItems: number;
  gateReason: string | null;
  /** Expected QC-2 minutes for the window's bundles (reserve, PRD §9.1). */
  qc2ReserveMin: number;
  criticalBlocker: boolean;
  currentAssigneeId: number | null;
}

export interface PlannerParams {
  /** First and last day of the window (start is normally today). */
  start: IsoDate;
  end: IsoDate;
  holidays: Holidays;
  /** Portfolio order, highest priority first (setting `portfolio_priority`). */
  portfolioOrder: readonly string[];
  contingencyPct: number;
  /** Page → person: kept as given (FR-D.4). */
  pins: Readonly<Record<string, number>>;
}

export type Risk = 'ON_TRACK' | 'AT_RISK' | 'WILL_MISS';
export const RISK_LABELS: Record<Risk, string> = {
  ON_TRACK: 'On track',
  AT_RISK: 'At risk',
  WILL_MISS: 'Will miss',
};

export interface PlannedPage {
  pageId: string;
  assigneeId: number;
  start: IsoDate;
  finish: IsoDate;
  due: IsoDate;
  risk: Risk;
  estimateMin: number;
  unestimatedItems: number;
  pinned: boolean;
  reason: string;
}

export interface CannotAssign {
  pageId: string;
  reason: string;
}

export interface PersonSummary {
  id: number;
  name: string;
  hoursConfirmed: boolean;
  capacityMin: number;
  qc2ReserveMin: number;
  currentLoadMin: number;
  proposedMin: number;
  loadAfterMin: number;
  /** (current + proposed + QC-2 reserve) ÷ capacity, %; null with no capacity. */
  utilisationPct: number | null;
  pages: number;
  risks: Record<Risk, number>;
  rationale: string;
}

export interface Feasibility {
  workingDays: number;
  /** Planned work × (1 + contingency), in minutes. */
  demandMin: number;
  /** Free time after current load and the QC-2 reserve, in minutes. */
  capacityMin: number;
  shortfallMin: number;
  /** Shortfall in people at 7 h a day for the window. */
  shortfallFte: number;
  /** When the team would finish all planned and current work at full capacity. */
  projectedFinish: IsoDate | null;
  unestimatedItems: number;
  contingencyPct: number;
}

export interface PlanResult {
  assignments: PlannedPage[];
  cannotAssign: CannotAssign[];
  people: PersonSummary[];
  feasibility: Feasibility;
  options: {
    /** Pages left out for lack of capacity, by portfolio: candidates to move later. */
    reprioritise: { portfolio: string; pages: number; minutes: number }[];
    /** Extra people at 7 h a day needed to cover the shortfall. */
    addPeople: number;
    /** The finish date with current capacity. */
    moveDateTo: IsoDate | null;
  };
}

const STANDARD_DAY_MIN = 7 * 60;

/** A person's free minutes per working day, used up from the earliest day. */
class Calendar {
  readonly days: { date: IsoDate; free: number }[];
  private index = 0;

  constructor(days: { date: IsoDate; free: number }[]) {
    this.days = days.map((d) => ({ ...d }));
  }

  get freeMin() {
    return this.days.slice(this.index).reduce((n, d) => n + d.free, 0);
  }

  /** Where `minutes` would start and finish if appended now; null if it doesn't fit. */
  peek(minutes: number): { start: IsoDate; finish: IsoDate } | null {
    let i = this.index;
    while (i < this.days.length && this.days[i]!.free <= 0) i++;
    if (i >= this.days.length) return null;
    const start = this.days[i]!.date;
    if (minutes <= 0) return { start, finish: start };
    let left = minutes;
    for (; i < this.days.length; i++) {
      left -= this.days[i]!.free;
      if (left <= 0) return { start, finish: this.days[i]!.date };
    }
    return null;
  }

  /** Uses up `minutes` from the earliest free day; whatever doesn't fit is dropped. */
  take(minutes: number) {
    let left = minutes;
    while (left > 0 && this.index < this.days.length) {
      const day = this.days[this.index]!;
      const used = Math.min(day.free, left);
      day.free -= used;
      left -= used;
      if (day.free <= 0) this.index++;
    }
  }
}

function workingDays(start: IsoDate, end: IsoDate, holidays: Holidays): IsoDate[] {
  const days: IsoDate[] = [];
  for (let d = start; d <= end; d = addDays(d, 1)) if (isWorkingDay(d, holidays)) days.push(d);
  return days;
}

export function riskOf(finish: IsoDate, due: IsoDate, holidays: Holidays): Risk {
  if (finish <= addWorkingDays(due, -1, holidays)) return 'ON_TRACK';
  if (finish <= due) return 'AT_RISK';
  return 'WILL_MISS';
}

const hours = (min: number) => `${Math.round((min / 60) * 10) / 10} h`;

export function planWorkload(
  people: readonly PlannerPerson[],
  pages: readonly PlannerPage[],
  params: PlannerParams,
): PlanResult {
  const { holidays } = params;
  const days = workingDays(params.start, params.end, holidays);
  const cannotAssign: CannotAssign[] = [];

  // 1. Eligibility (§9.3 step 1, FR-D.6).
  const eligible: PlannerPage[] = [];
  for (const p of [...pages].sort((a, b) => a.id.localeCompare(b.id))) {
    const ready = p.estimatedItems + p.unestimatedItems;
    if (p.criticalBlocker) cannotAssign.push({ pageId: p.id, reason: 'Open critical blocker.' });
    else if (ready === 0 && p.gatedItems > 0) {
      cannotAssign.push({ pageId: p.id, reason: p.gateReason ?? 'Waiting for a gate to open.' });
    } else if (ready === 0) {
      continue; // Nothing to do in this window.
    } else if (p.estimatedItems === 0) {
      cannotAssign.push({ pageId: p.id, reason: 'No estimate for its open items.' });
    } else eligible.push(p);
  }

  // QC-2 reserve: shared evenly by the QC-2 reviewers, spread over the window (§9.1).
  const reviewers = people.filter((p) => p.qc2);
  const reserveTotal = [...eligible].reduce((n, p) => n + p.qc2ReserveMin, 0);
  const reserveShare = reviewers.length ? reserveTotal / reviewers.length : 0;
  const reservePerDay = days.length ? reserveShare / days.length : 0;

  // 3. Capacity calendars: daily hours less leave, less reserve, less current load.
  const calendars = new Map<number, Calendar>();
  const capacity = new Map<number, number>();
  for (const person of people) {
    const cal = new Calendar(
      days.map((date) => {
        const base = availableHours(date, person.dailyHours, holidays, person.leave) * 60;
        return { date, free: Math.max(0, base - (person.qc2 ? reservePerDay : 0)) };
      }),
    );
    capacity.set(
      person.id,
      days.reduce(
        (n, d) => n + availableHours(d, person.dailyHours, holidays, person.leave) * 60,
        0,
      ),
    );
    cal.take(person.currentLoadMin);
    calendars.set(person.id, cal);
  }
  const freeBefore = new Map([...calendars].map(([id, c]) => [id, c.freeMin]));

  // 2. Order: priority rank, portfolio order, baseline week, due date, larger first, Page ID.
  // A page in several portfolios ("Network; Cloud") ranks with the highest-priority one of them.
  const portfolioRank = (p: PlannerPage) => {
    const atoms = portfolioAtoms(p.portfolio);
    const ranks = (atoms.length ? atoms : [NO_PORTFOLIO]).map((a) => {
      const i = params.portfolioOrder.indexOf(a);
      return i < 0 ? params.portfolioOrder.length : i;
    });
    return Math.min(...ranks);
  };
  const ordered = [...eligible].sort(
    (a, b) =>
      (a.priorityRank ?? Infinity) - (b.priorityRank ?? Infinity) ||
      portfolioRank(a) - portfolioRank(b) ||
      (a.baselineStart ?? '9999').localeCompare(b.baselineStart ?? '9999') ||
      (a.dueDate ?? '9999').localeCompare(b.dueDate ?? '9999') ||
      b.estimateMin - a.estimateMin ||
      a.id.localeCompare(b.id),
  );

  // 4. Place each page with whoever finishes it earliest.
  const proposed = new Map<number, number>(people.map((p) => [p.id, 0]));
  const holds = new Map<number, Set<string>>(people.map((p) => [p.id, new Set(p.portfolios)]));
  const earliestWins = new Map<number, number>(people.map((p) => [p.id, 0]));
  const assignments: PlannedPage[] = [];
  const unplaced: PlannerPage[] = [];
  const utilisation = (id: number) => {
    const cap = capacity.get(id)!;
    const person = people.find((p) => p.id === id)!;
    return cap === 0 ? Infinity : (person.currentLoadMin + proposed.get(id)!) / cap;
  };

  for (const page of ordered) {
    const pinned = params.pins[page.id];
    const candidates = pinned !== undefined ? people.filter((p) => p.id === pinned) : people;
    const options = candidates
      .map((person) => ({ person, slot: calendars.get(person.id)!.peek(page.estimateMin) }))
      .filter(
        (o): o is { person: PlannerPerson; slot: { start: IsoDate; finish: IsoDate } } =>
          o.slot !== null,
      );
    if (options.length === 0) {
      unplaced.push(page);
      cannotAssign.push({
        pageId: page.id,
        reason:
          pinned !== undefined
            ? 'The pinned person has no capacity left in the window.'
            : 'No capacity left in the window.',
      });
      continue;
    }
    const portfolio = page.portfolio ?? NO_PORTFOLIO;
    options.sort(
      (a, b) =>
        a.slot.finish.localeCompare(b.slot.finish) ||
        utilisation(a.person.id) - utilisation(b.person.id) ||
        Number(holds.get(b.person.id)!.has(portfolio)) -
          Number(holds.get(a.person.id)!.has(portfolio)) ||
        a.person.id - b.person.id,
    );
    const best = options[0]!;
    const runnerUp = options[1];
    calendars.get(best.person.id)!.take(page.estimateMin);
    proposed.set(best.person.id, proposed.get(best.person.id)! + page.estimateMin);
    holds.get(best.person.id)!.add(portfolio);
    const strictlyEarliest = !runnerUp || runnerUp.slot.finish > best.slot.finish;
    if (strictlyEarliest) earliestWins.set(best.person.id, earliestWins.get(best.person.id)! + 1);

    const due = page.dueDate ?? page.baselineDue ?? params.end;
    assignments.push({
      pageId: page.id,
      assigneeId: best.person.id,
      start: best.slot.start,
      finish: best.slot.finish,
      due,
      risk: riskOf(best.slot.finish, due, holidays),
      estimateMin: page.estimateMin,
      unestimatedItems: page.unestimatedItems,
      pinned: pinned !== undefined,
      reason:
        pinned !== undefined
          ? `Pinned to ${best.person.name}.`
          : strictlyEarliest
            ? `Earliest finish (${shortDate(best.slot.finish)}) of ${options.length} people.`
            : `Tied on finish date (${shortDate(best.slot.finish)}); chosen for lower load or the same portfolio.`,
    });
  }

  // 5–7. People summaries with a plain-language rationale.
  const summaries: PersonSummary[] = people.map((person) => {
    const mine = assignments.filter((a) => a.assigneeId === person.id);
    const cap = capacity.get(person.id)!;
    const reserve = person.qc2 ? Math.round(reserveShare) : 0;
    const proposedMin = proposed.get(person.id)!;
    const loadAfterMin = person.currentLoadMin + proposedMin + reserve;
    const risks = { ON_TRACK: 0, AT_RISK: 0, WILL_MISS: 0 } as Record<Risk, number>;
    for (const a of mine) risks[a.risk] += 1;
    const util = cap === 0 ? null : Math.round((loadAfterMin / cap) * 100);
    const parts = [
      `${person.name}: ${hours(freeBefore.get(person.id)!)} free before ${shortDate(params.end)}${person.hoursConfirmed ? '' : ` (assuming ${person.dailyHours} h a day, not confirmed)`}.`,
      person.currentPages
        ? `Already holds ${person.currentPages} pages (${hours(person.currentLoadMin)} left).`
        : '',
      mine.length
        ? // Someone with pages always has capacity, so utilisation is known here.
          `Proposed ${mine.length} pages, ${hours(proposedMin)} → ${util}% utilisation.`
        : 'No pages proposed.',
      mine.length && earliestWins.get(person.id)
        ? `Chosen for the earliest finish on ${earliestWins.get(person.id)} of ${mine.length} pages.`
        : '',
      reserve ? `Includes ${hours(reserve)} of QC-2 reviews.` : '',
    ];
    return {
      id: person.id,
      name: person.name,
      hoursConfirmed: person.hoursConfirmed,
      capacityMin: Math.round(cap),
      qc2ReserveMin: reserve,
      currentLoadMin: person.currentLoadMin,
      proposedMin,
      loadAfterMin: Math.round(loadAfterMin),
      utilisationPct: util,
      pages: mine.length,
      risks,
      rationale: parts.filter(Boolean).join(' '),
    };
  });

  // 6. Feasibility for the window, with contingency (§9.3 step 6).
  const planned = eligible.reduce((n, p) => n + p.estimateMin, 0);
  const demandMin = Math.round((planned + reserveTotal) * (1 + params.contingencyPct / 100));
  const freeMin = Math.round([...freeBefore.values()].reduce((n, v) => n + v, 0) + reserveTotal);
  const shortfallMin = Math.max(0, demandMin - freeMin);
  const teamPerDay = people.reduce((n, p) => n + p.dailyHours * 60, 0);
  const allWork = demandMin + people.reduce((n, p) => n + p.currentLoadMin, 0);
  const projectedFinish =
    teamPerDay > 0
      ? addWorkingDays(params.start, Math.max(0, Math.ceil(allWork / teamPerDay) - 1), holidays)
      : null;
  const wd = Math.max(1, countWorkingDays(params.start, params.end, holidays));

  const byPortfolio = new Map<string, { pages: number; minutes: number }>();
  for (const p of unplaced) {
    const k = p.portfolio ?? NO_PORTFOLIO;
    const g = byPortfolio.get(k) ?? { pages: 0, minutes: 0 };
    byPortfolio.set(k, { pages: g.pages + 1, minutes: g.minutes + p.estimateMin });
  }

  return {
    assignments,
    cannotAssign,
    people: summaries,
    feasibility: {
      workingDays: days.length,
      demandMin,
      capacityMin: freeMin,
      shortfallMin,
      shortfallFte: Math.round((shortfallMin / (wd * STANDARD_DAY_MIN)) * 10) / 10,
      projectedFinish,
      unestimatedItems: eligible.reduce((n, p) => n + p.unestimatedItems, 0),
      contingencyPct: params.contingencyPct,
    },
    options: {
      reprioritise: [...byPortfolio.entries()]
        .map(([portfolio, g]) => ({ portfolio, ...g }))
        .sort((a, b) => b.minutes - a.minutes || a.portfolio.localeCompare(b.portfolio)),
      addPeople: Math.ceil(shortfallMin / (wd * STANDARD_DAY_MIN)),
      moveDateTo: projectedFinish,
    },
  };
}
