// Working-day calendar (PRD §4): business dates are calendar days in Asia/Kolkata, written as
// ISO strings (YYYY-MM-DD). A working day is Monday–Friday and not a holiday.
// Arithmetic is done in UTC on date-only values, so DST and the host time zone never matter.

export type IsoDate = string;
export type Holidays = ReadonlySet<IsoDate>;

const DAY_MS = 86_400_000;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

function toUtc(date: IsoDate): number {
  if (!ISO_DATE.test(date)) throw new Error(`Not an ISO date: ${date}`);
  const t = Date.parse(`${date}T00:00:00Z`);
  if (Number.isNaN(t) || new Date(t).toISOString().slice(0, 10) !== date) {
    throw new Error(`Not a real date: ${date}`);
  }
  return t;
}
const fromUtc = (t: number): IsoDate => new Date(t).toISOString().slice(0, 10);

/** "29 Nov" for messages. */
export const shortDate = (d: IsoDate) =>
  new Date(toUtc(d)).toLocaleDateString('en-GB', {
    timeZone: 'UTC',
    day: 'numeric',
    month: 'short',
  });

export function addDays(date: IsoDate, days: number): IsoDate {
  return fromUtc(toUtc(date) + days * DAY_MS);
}

/** Calendar date at `now` in the given time zone (default Asia/Kolkata). */
export function todayIn(now: Date = new Date(), timeZone = 'Asia/Kolkata'): IsoDate {
  // en-CA formats as YYYY-MM-DD.
  return new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now);
}

/** 1 = Monday … 7 = Sunday. */
export function isoWeekday(date: IsoDate): number {
  const d = new Date(toUtc(date)).getUTCDay();
  return d === 0 ? 7 : d;
}

export function isWorkingDay(date: IsoDate, holidays: Holidays): boolean {
  return isoWeekday(date) <= 5 && !holidays.has(date);
}

/** Monday of the week containing `date` (weeks start on Monday, PRD §8.4). */
export function weekStart(date: IsoDate): IsoDate {
  return addDays(date, 1 - isoWeekday(date));
}

/**
 * Move `n` working days from `date`, not counting `date` itself (like Excel's WORKDAY).
 * n = 0 returns `date` unchanged, even if it is not a working day.
 */
export function addWorkingDays(date: IsoDate, n: number, holidays: Holidays): IsoDate {
  if (!Number.isInteger(n)) throw new Error(`Working days must be a whole number: ${n}`);
  const step = Math.sign(n);
  let remaining = Math.abs(n);
  let d = date;
  while (remaining > 0) {
    d = addDays(d, step);
    if (isWorkingDay(d, holidays)) remaining--;
  }
  return d;
}

/**
 * Working days from `from` to `to`: those after `from` up to and including `to`.
 * Negative when `to` is before `from`. Due today → 0; due tomorrow (a working day) → 1;
 * one working day overdue → -1 (PRD §10.1 "within 2 WD", "overdue > 3 WD").
 */
export function workingDaysBetween(from: IsoDate, to: IsoDate, holidays: Holidays): number {
  const a = toUtc(from);
  const b = toUtc(to);
  if (a === b) return 0;
  const [lo, hi, sign] = a < b ? [a, b, 1] : [b, a, -1];
  let count = 0;
  for (let t = lo + DAY_MS; t <= hi; t += DAY_MS) {
    if (isWorkingDay(fromUtc(t), holidays)) count++;
  }
  return sign * count;
}

/** Working days in [from, to], both included (like Excel's NETWORKDAYS); 0 if `to` < `from`. */
export function countWorkingDays(from: IsoDate, to: IsoDate, holidays: Holidays): number {
  if (toUtc(to) < toUtc(from)) return 0;
  return workingDaysBetween(addDays(from, -1), to, holidays);
}

/** Hours someone can work on `date`: their daily hours less leave, never below zero. */
export function availableHours(
  date: IsoDate,
  dailyHours: number,
  holidays: Holidays,
  leaveHours: ReadonlyMap<IsoDate, number | null> = new Map(),
): number {
  if (!isWorkingDay(date, holidays)) return 0;
  if (!leaveHours.has(date)) return dailyHours;
  const off = leaveHours.get(date);
  return off == null ? 0 : Math.max(0, dailyHours - off);
}

/** Total available hours over [from, to], both included. */
export function availableHoursBetween(
  from: IsoDate,
  to: IsoDate,
  dailyHours: number,
  holidays: Holidays,
  leaveHours?: ReadonlyMap<IsoDate, number | null>,
): number {
  let total = 0;
  for (let d = from; toUtc(d) <= toUtc(to); d = addDays(d, 1)) {
    total += availableHours(d, dailyHours, holidays, leaveHours);
  }
  return total;
}
