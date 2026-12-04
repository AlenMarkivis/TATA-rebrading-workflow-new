// What-if for later inputs (19 Nov 2026). The plan has work that needs nothing from outside
// (Phase 1A) and work that waits for the design agency's theme (Phase 1B). This answers "what
// happens to Phase 1 if the design inputs, or pages still to be designed, arrive on another
// date" from the open work and the team's capacity. It changes nothing: the plan's own dates stay
// as they are. Pure functions, so the screen recomputes as the dates are changed.
import {
  addDays,
  addWorkingDays,
  countWorkingDays,
  isWorkingDay,
  workingDaysBetween,
  type Holidays,
  type IsoDate,
} from './calendar';

/** Open Phase-1 work of one kind of change, as the tracker holds it. */
export interface WhatIfWorkType {
  code: string;
  name: string;
  /** P1A needs no design inputs; P1B waits for them. */
  phase: 'P1A' | 'P1B';
  /** Changes not yet done (and not N/A) on in-scope pages. */
  openItems: number;
  /** Minutes still to do on the open changes that have an estimate. */
  estimatedMin: number;
  /** Open changes without an estimate: counted only with an assumption. */
  unestimatedItems: number;
  /** The default estimate for this kind of change, if the admins set one. */
  defaultMin: number | null;
}

/** The plan as it stands today. */
export interface WhatIfBase {
  today: IsoDate;
  holidays: Holidays;
  /** Phase-1 completion (milestone P1_GO_LIVE). */
  deadline: IsoDate;
  /** Working days kept before the deadline for QC and approvals. */
  qcReserveWd: number;
  /** The plan's date for the design inputs (milestone DESIGN_INPUTS). */
  designInputs: IsoDate;
  /** What the people who implement pages can do in a working day, together. */
  teamDailyMin: number;
  implementers: number;
  contingencyPct: number;
  types: readonly WhatIfWorkType[];
  /**
   * Pages with a design-dependent change still open. None of them can pass its page QC before
   * that change is done, so all of them are finished and checked after the design inputs.
   */
  pagesWaitingForDesign: number;
}

export interface WhatIfAssumptions {
  /** When the design inputs arrive. */
  designInputs: IsoDate;
  teamDailyMin: number;
  contingencyPct: number;
  /** Minutes for each change without an estimate, by kind of change; none = not counted. */
  perItemMin: Readonly<Record<string, number>>;
  /** Pages whose design arrives later still: their date, how many, and the work on each. */
  newPages: { date: IsoDate; count: number; minutesEach: number } | null;
}

export interface WhatIfOutcome {
  /** First working day design-dependent work can be done. */
  designStart: IsoDate;
  /** Implementation has to be finished by the end of this day to leave the QC reserve. */
  cutoff: IsoDate;
  /** Working days from `designStart` to `cutoff`, both included. */
  designWindowWd: number;
  /** Work that needs no design, and work that waits for it, in minutes with contingency. */
  beforeDesignMin: number;
  designMin: number;
  /** Changes left out because they have neither an estimate nor an assumption. */
  uncounted: { code: string; name: string; items: number }[];
  /** Design-dependent minutes per working day of its window; null when there is no window. */
  designPerDayMin: number | null;
  /** That, as a share of what the team can do in a day. */
  designLoadPct: number | null;
  /** The day the last Phase-1 change is done at the team's pace; null if it never is. */
  finish: IsoDate | null;
  /** Working days after the cut-off (negative = days to spare). */
  finishVsCutoffWd: number | null;
  /** Working days after the deadline (negative = days to spare). */
  finishVsDeadlineWd: number | null;
  /** Team time that could not be used because only design-dependent work was left. */
  idleMin: number;
  /** Working days from `designStart` to the deadline, both included: QC reserve and all. */
  finishWindowWd: number;
  /** Pages to finish and pass QC per working day in that stretch; null without one. */
  pagesPerDay: number | null;
  /** People to add from `designStart` to finish by the cut-off; null if 40 are not enough. */
  extraPeople: number | null;
  newPages: {
    /** First working day they can be worked on. */
    start: IsoDate;
    workMin: number;
    /** Done if they are taken up as soon as they arrive, one person on each page. */
    finish: IsoDate | null;
    finishVsDeadlineWd: number | null;
    /** Working days between their arrival and the cut-off (0 = none). */
    daysBeforeCutoff: number;
  } | null;
}

const firstWorkingDay = (date: IsoDate, holidays: Holidays): IsoDate => {
  let d = date;
  while (!isWorkingDay(d, holidays)) d = addDays(d, 1);
  return d;
};
const later = (a: IsoDate, b: IsoDate) => (a > b ? a : b);

/** How long the simulation looks ahead before giving up (about three years). */
const HORIZON_DAYS = 1100;
const MAX_EXTRA_PEOPLE = 40;

interface Pools {
  /** Needs no design: can be done from today. */
  a: number;
  /** Waits for the design inputs. */
  b: number;
  /** The new pages. */
  n: number;
}

/**
 * Works through the pools day by day at the team's capacity. New pages come first once they
 * arrive (at most `newPagesDailyMin` a day: a page is one person's job), then design-dependent
 * work, then the rest; the team is never idle while something can be done. Returns the day each
 * pool is finished and the time lost waiting for the design inputs.
 */
function simulate(
  today: IsoDate,
  holidays: Holidays,
  pools: Pools,
  starts: { design: IsoDate; newPages: IsoDate | null },
  dailyMin: (day: IsoDate) => number,
  newPagesDailyMin: number,
) {
  let { a, b, n } = pools;
  const done: { a: IsoDate | null; b: IsoDate | null; n: IsoDate | null } = {
    a: a <= 0 ? today : null,
    b: b <= 0 ? today : null,
    n: n <= 0 ? today : null,
  };
  let idleMin = 0;
  let day = today;
  for (let i = 0; i < HORIZON_DAYS && (a > 0 || b > 0 || n > 0); i++, day = addDays(day, 1)) {
    if (!isWorkingDay(day, holidays)) continue;
    let left = Math.max(0, dailyMin(day));
    if (left === 0) continue;
    if (n > 0 && starts.newPages !== null && day >= starts.newPages) {
      const used = Math.min(left, n, newPagesDailyMin);
      n -= used;
      left -= used;
      if (n <= 0) done.n = day;
    }
    if (b > 0 && day >= starts.design) {
      const used = Math.min(left, b);
      b -= used;
      left -= used;
      if (b <= 0) done.b = day;
    }
    if (a > 0) {
      const used = Math.min(left, a);
      a -= used;
      left -= used;
      if (a <= 0) done.a = day;
    }
    // Time left over while design-dependent work is still waiting for its inputs is lost.
    if (left > 0 && b > 0) idleMin += left;
  }
  return { done, idleMin };
}

/** The outcome of the plan under these assumptions. */
export function whatIf(base: WhatIfBase, assume: WhatIfAssumptions): WhatIfOutcome {
  const { today, holidays } = base;
  const factor = 1 + Math.max(0, assume.contingencyPct) / 100;
  const uncounted: WhatIfOutcome['uncounted'] = [];
  const minutes = { P1A: 0, P1B: 0 };
  for (const t of base.types) {
    const each = assume.perItemMin[t.code];
    const assumed = each !== undefined && each > 0 ? each * t.unestimatedItems : 0;
    if (assumed === 0 && t.unestimatedItems > 0) {
      uncounted.push({ code: t.code, name: t.name, items: t.unestimatedItems });
    }
    minutes[t.phase] += t.estimatedMin + assumed;
  }
  const beforeDesignMin = Math.round(minutes.P1A * factor);
  const designMin = Math.round(minutes.P1B * factor);

  const designStart = firstWorkingDay(later(assume.designInputs, today), holidays);
  const cutoff = addWorkingDays(base.deadline, -base.qcReserveWd, holidays);
  const designWindowWd = countWorkingDays(designStart, cutoff, holidays);
  const finishWindowWd = countWorkingDays(designStart, base.deadline, holidays);
  const teamDailyMin = Math.max(0, assume.teamDailyMin);

  const np = assume.newPages;
  const newStart = np ? firstWorkingDay(later(np.date, today), holidays) : null;
  const newMin = np ? Math.round(Math.max(0, np.count) * Math.max(0, np.minutesEach) * factor) : 0;
  const pools: Pools = { a: beforeDesignMin, b: designMin, n: newMin };
  const starts = { design: designStart, newPages: newStart };
  // One person's day, for the people to add and for the new pages (one person on each).
  const personMin =
    base.implementers > 0 ? Math.round(base.teamDailyMin / base.implementers) : 7 * 60;
  const newPagesDailyMin = np ? Math.max(0, Math.round(np.count)) * personMin : 0;
  const run = simulate(today, holidays, pools, starts, () => teamDailyMin, newPagesDailyMin);

  // Phase 1 is the planned work; the new pages are reported on their own.
  const finish = run.done.a !== null && run.done.b !== null ? later(run.done.a, run.done.b) : null;
  const versus = (target: IsoDate, day: IsoDate | null) =>
    day === null ? null : workingDaysBetween(target, day, holidays);

  // People to add for the design-dependent stretch so that the planned work makes the cut-off.
  let extraPeople: number | null = null;
  for (let k = 0; k <= MAX_EXTRA_PEOPLE; k++) {
    const r = simulate(
      today,
      holidays,
      pools,
      starts,
      (day) => (day >= designStart ? teamDailyMin + k * personMin : teamDailyMin),
      newPagesDailyMin,
    );
    if (r.done.a !== null && r.done.b !== null && later(r.done.a, r.done.b) <= cutoff) {
      extraPeople = k;
      break;
    }
  }

  return {
    designStart,
    cutoff,
    designWindowWd,
    beforeDesignMin,
    designMin,
    uncounted,
    designPerDayMin: designWindowWd > 0 ? Math.round(designMin / designWindowWd) : null,
    designLoadPct:
      designWindowWd > 0 && teamDailyMin > 0
        ? Math.round((designMin / designWindowWd / teamDailyMin) * 100)
        : null,
    finish,
    finishVsCutoffWd: versus(cutoff, finish),
    finishVsDeadlineWd: versus(base.deadline, finish),
    idleMin: Math.round(run.idleMin),
    finishWindowWd,
    pagesPerDay: finishWindowWd > 0 ? Math.ceil(base.pagesWaitingForDesign / finishWindowWd) : null,
    extraPeople,
    newPages:
      np && newStart
        ? {
            start: newStart,
            workMin: newMin,
            finish: run.done.n,
            finishVsDeadlineWd: versus(base.deadline, run.done.n),
            daysBeforeCutoff: countWorkingDays(newStart, cutoff, holidays),
          }
        : null,
  };
}

/** The plan's own assumptions: its design date, the team as it is, no new pages. */
export const planAssumptions = (
  base: WhatIfBase,
  perItemMin: Readonly<Record<string, number>> = {},
): WhatIfAssumptions => ({
  designInputs: base.designInputs,
  teamDailyMin: base.teamDailyMin,
  contingencyPct: base.contingencyPct,
  perItemMin,
  newPages: null,
});
