// In-app alert rules (PRD §10). `evaluateAlerts` turns the current state into the set of alerts
// that should be open; `reconcileAlerts` compares that set with the alerts already stored and says
// what to create, update, escalate and resolve. Both are pure, so the timing of every rule can be
// tested with a fixed clock.
import type { BlockerSeverity } from './blockers';
import {
  BUNDLE_TYPES,
  PHASES,
  WIP_CHECK_SINCE,
  WIP_QC_BUNDLE,
  type Capability,
  type Phase,
} from './catalogue';
import {
  isWorkingDay,
  shortDate,
  todayIn,
  workingDaysBetween,
  type Holidays,
  type IsoDate,
} from './calendar';
import {
  bundleImplementers,
  bundleStates,
  coveredItems,
  currentAttempt,
  effectiveReviews,
  itemType,
  pageStatus,
  phase1Implementers,
  phaseFinished,
  type ItemInput,
  type QcReviewInput,
} from './status';

export const ALERT_RULES = [
  'DUE_SOON',
  'OVERDUE',
  'NOT_STARTED',
  'QC1_PENDING',
  'QC2_PENDING',
  'QC_FAILED',
  'REPEATED_REWORK',
  'BLOCKER_RAISED',
  'APPROVAL_PENDING',
  'UNASSIGNED',
  'MISSING_STAGING',
  'OVER_CAPACITY',
  'MILESTONE_RISK',
  'GATE_OVERDUE',
] as const;
export type AlertRule = (typeof ALERT_RULES)[number];

export const ALERT_RULE_LABELS: Record<AlertRule, string> = {
  DUE_SOON: 'Due soon',
  OVERDUE: 'Overdue',
  NOT_STARTED: 'Not started',
  QC1_PENDING: 'Waiting for QC-1',
  QC2_PENDING: 'Waiting for QC-2',
  QC_FAILED: 'QC failed',
  REPEATED_REWORK: 'Repeated rework',
  BLOCKER_RAISED: 'Blocker open',
  APPROVAL_PENDING: 'Waiting for approval',
  UNASSIGNED: 'Unassigned',
  MISSING_STAGING: 'No staging URL',
  OVER_CAPACITY: 'Over capacity',
  MILESTONE_RISK: 'Milestone at risk',
  GATE_OVERDUE: 'Milestone not achieved',
};

export const SEVERITIES = ['INFO', 'WARNING', 'HIGH', 'CRITICAL'] as const;
export type Severity = (typeof SEVERITIES)[number];
export const SEVERITY_LABELS: Record<Severity, string> = {
  INFO: 'Info',
  WARNING: 'Warning',
  HIGH: 'High',
  CRITICAL: 'Critical',
};

export type AlertEntityType = 'phase' | 'bundle' | 'page' | 'blocker' | 'user' | 'milestone';

export const GO_LIVE_MILESTONE = 'P1_GO_LIVE';

export interface AlertItem extends ItemInput {
  startedAt: Date | null;
}

export interface AlertReview extends QcReviewInput {
  at: Date;
  failedItemCodes: readonly string[];
}

export interface AlertPhase {
  plannedStart: IsoDate | null;
  dueDate: IsoDate | null;
  baselineStart: IsoDate | null;
}

export interface AlertPage {
  id: string;
  name: string;
  inScope: boolean;
  assigneeId: number | null;
  hasStagingUrl: boolean;
  /** An active release approval exists. */
  approved: boolean;
  /** Part of a Phase-1 release event. */
  released: boolean;
  items: readonly AlertItem[];
  reviews: readonly AlertReview[];
  phases: Partial<Record<Phase, AlertPhase>>;
}

export interface AlertBlocker {
  id: number;
  pageId: string;
  severity: BlockerSeverity;
  ownerId: number | null;
  raisedAt: Date;
  description: string;
}

/** An active user. Recipients who are not active are dropped. */
export interface AlertPerson {
  id: number;
  name: string;
  capabilities: readonly Capability[];
}

export interface AlertMilestone {
  code: string;
  name: string;
  plannedDate: IsoDate;
  achieved: boolean;
}

export interface AlertWorkload {
  userId: number;
  name: string;
  remainingMin: number;
  /** Null when there is no capacity left in the window. */
  utilisationPct: number | null;
  hoursConfirmed: boolean;
}

/** Team-wide figures. Only the scheduled sweep has them; a single page change does not. */
export interface TeamOutlook {
  windowEnd: IsoDate;
  workload: readonly AlertWorkload[];
  projectedFinish: IsoDate | null;
  projectionBasis: 'burn' | 'capacity' | null;
  milestones: readonly AlertMilestone[];
}

export interface AlertInput {
  pages: readonly AlertPage[];
  /** Open blockers. */
  blockers: readonly AlertBlocker[];
  people: readonly AlertPerson[];
  team?: TeamOutlook;
}

/** Thresholds in working days (and one percentage), from the settings (DATA_MODEL §7). */
export interface AlertSettings {
  dueSoonWd: number;
  overdueEscalateWd: number;
  qc1PendingWd: number;
  qc2PendingWd: number;
  qc2PendingHighWd: number;
  blockerAgedWd: number;
  approvalPendingWd: number;
  unassignedLeadWd: number;
  missingStagingLeadWd: number;
  overCapacityHighPct: number;
}

export interface AlertContext {
  now: Date;
  timeZone: string;
  holidays: Holidays;
  settings: AlertSettings;
  /** The project lead (Aayush in PRD §10.1). */
  leadIds: readonly number[];
  /** The project manager, who gets escalations (Neha, C27). */
  pmIds: readonly number[];
}

export interface DesiredAlert {
  rule: AlertRule;
  severity: Severity;
  /** Escalation level: 0, or 1 once escalated. */
  level: number;
  entityType: AlertEntityType;
  entityId: string;
  /** The page the alert is about, if any; scopes re-evaluation after a page changes. */
  pageId: string | null;
  recipients: number[];
  message: string;
}

const PHASE1_BUNDLES = BUNDLE_TYPES.filter((b) => b.decidesRelease).map((b) => b.code);
/** How a QC group reads at the start of an alert message. */
const GROUP_SUBJECT: Record<string, string> = {
  B1: 'Nomenclature',
  BW: 'The work in progress',
  B2: 'The page',
  B4: 'After go-live',
};
const phaseLabel = (p: Phase) => `Phase ${p.slice(1)}`;
const wd = (n: number) => `${n} working day${n === 1 ? '' : 's'}`;
const STAGE_LABEL = { QC1: 'QC-1', QC2: 'QC-2' } as const;

const latest = (dates: readonly (Date | null | undefined)[]): Date | null => {
  const times = dates.filter((d): d is Date => d instanceof Date).map((d) => d.getTime());
  return times.length === 0 ? null : new Date(Math.max(...times));
};

export function evaluateAlerts(input: AlertInput, ctx: AlertContext): DesiredAlert[] {
  const { settings: s, holidays } = ctx;
  const today = todayIn(ctx.now, ctx.timeZone);
  const dayOf = (d: Date) => todayIn(d, ctx.timeZone);
  const since = (d: IsoDate) => workingDaysBetween(d, today, holidays);
  const until = (d: IsoDate) => workingDaysBetween(today, d, holidays);
  const active = new Set(input.people.map((p) => p.id));
  const withCapability = (c: Capability) =>
    input.people.filter((p) => p.capabilities.includes(c)).map((p) => p.id);
  const lead = ctx.leadIds;
  const pm = ctx.pmIds;

  const out: DesiredAlert[] = [];
  const add = (
    a: Omit<DesiredAlert, 'recipients'> & { recipients: readonly (number | null)[] },
  ) => {
    const keep = (ids: readonly (number | null)[]) =>
      [...new Set(ids)].filter((id): id is number => id !== null && active.has(id));
    // An alert nobody can see is no use: it falls back to the lead.
    const recipients = keep(a.recipients).length > 0 ? keep(a.recipients) : keep(lead);
    out.push({ ...a, recipients: recipients.sort((x, y) => x - y) });
  };

  for (const page of input.pages) {
    if (!page.inScope) continue;
    const states = bundleStates(page.items, page.reviews);
    const status = pageStatus(page, states);
    const applicable = page.items.filter((i) => i.status !== 'NA');
    const at = (entityType: AlertEntityType, suffix?: string) => ({
      entityType,
      entityId: suffix ? `${page.id}:${suffix}` : page.id,
      pageId: page.id,
    });

    // Phase dates: due soon, overdue (escalating), not started.
    for (const phase of PHASES) {
      const ph = page.phases[phase];
      if (!ph || phaseFinished(phase, page.items)) continue;
      if (ph.dueDate && ph.dueDate < today) {
        const late = since(ph.dueDate);
        const escalated = late > s.overdueEscalateWd;
        add({
          rule: 'OVERDUE',
          severity: escalated ? 'CRITICAL' : 'HIGH',
          level: escalated ? 1 : 0,
          ...at('phase', phase),
          recipients: [page.assigneeId, ...lead, ...(escalated ? pm : [])],
          message: `${phaseLabel(phase)} was due ${shortDate(ph.dueDate)}${late > 0 ? ` and is ${wd(late)} overdue` : ''}.`,
        });
      } else if (ph.dueDate && until(ph.dueDate) <= s.dueSoonWd) {
        const left = until(ph.dueDate);
        add({
          rule: 'DUE_SOON',
          severity: 'INFO',
          level: 0,
          ...at('phase', phase),
          recipients: [page.assigneeId],
          message: `${phaseLabel(phase)} is due ${left === 0 ? 'today' : `${shortDate(ph.dueDate)} (${wd(left)} left)`}.`,
        });
      }
      const started = applicable.some(
        (i) => itemType(i.code).phase === phase && (i.status !== 'NOT_STARTED' || i.startedAt),
      );
      if (ph.plannedStart && ph.plannedStart < today && !started) {
        add({
          rule: 'NOT_STARTED',
          severity: 'WARNING',
          level: 0,
          ...at('phase', phase),
          recipients: [page.assigneeId, ...lead],
          message: `${phaseLabel(phase)} was planned to start ${shortDate(ph.plannedStart)} and nothing has started.`,
        });
      }
    }

    // QC: waiting too long, failed, failed again.
    const reviews = effectiveReviews(page.reviews);
    for (const { code } of BUNDLE_TYPES) {
      const mine = reviews
        .filter((r) => r.bundle === code)
        .sort((a, b) => a.at.getTime() - b.at.getTime() || a.id - b.id);
      const inBundle = applicable.filter((i) => itemType(i.code).bundle === code);

      if (states[code] === 'AWAITING_QC1') {
        const from = latest(inBundle.map((i) => i.doneAt));
        const waited = from ? since(dayOf(from)) : 0;
        if (waited > s.qc1PendingWd) {
          add({
            rule: 'QC1_PENDING',
            severity: 'WARNING',
            level: 0,
            ...at('bundle', code),
            recipients: [page.assigneeId],
            message: `${GROUP_SUBJECT[code]} has waited ${wd(waited)} for QC-1.`,
          });
        }
      }
      if (states[code] === 'AWAITING_QC2') {
        // Waiting since the later of nomenclature's QC-1 pass and the last covered item done.
        const qc1 = reviews.filter(
          (r) =>
            r.bundle === 'B1' &&
            r.stage === 'QC1' &&
            r.result === 'PASS' &&
            r.attempt === currentAttempt('B1', page.reviews),
        );
        const from = latest([
          ...qc1.map((r) => r.at),
          ...coveredItems(code, applicable).map((i) => i.doneAt),
        ]);
        // The WIP check began on a known day: a page that was ready before it has waited only
        // since then, not since its last change.
        const ready = from ? dayOf(from) : null;
        const day =
          ready && code === WIP_QC_BUNDLE && ready < WIP_CHECK_SINCE ? WIP_CHECK_SINCE : ready;
        const waited = day ? since(day) : 0;
        if (waited > s.qc2PendingWd) {
          const high = waited > s.qc2PendingHighWd;
          const own = new Set(bundleImplementers(code, page.items));
          add({
            rule: 'QC2_PENDING',
            severity: high ? 'HIGH' : 'WARNING',
            level: high ? 1 : 0,
            ...at('bundle', code),
            recipients: [...withCapability('qc2').filter((id) => !own.has(id)), ...lead],
            message: `${GROUP_SUBJECT[code]} has waited ${wd(waited)} for QC-2.`,
          });
        }
      }

      const last = mine.at(-1);
      if (last?.result === 'FAIL') {
        const tagged = page.items
          .filter((i) => last.failedItemCodes.includes(i.code))
          .map((i) => i.implementerId);
        const implementers = tagged.some((id) => id !== null) ? tagged : [page.assigneeId];
        add({
          rule: 'QC_FAILED',
          severity: 'WARNING',
          level: 0,
          ...at('bundle', code),
          recipients: implementers,
          message: `${GROUP_SUBJECT[code]} failed ${STAGE_LABEL[last.stage]} on attempt ${last.attempt}: ${last.failedItemCodes.length} item${last.failedItemCodes.length === 1 ? '' : 's'} sent back for rework.`,
        });
        const fails = mine.filter((r) => r.result === 'FAIL').length;
        if (fails >= 2) {
          add({
            rule: 'REPEATED_REWORK',
            severity: 'HIGH',
            level: 0,
            ...at('bundle', code),
            recipients: [...implementers, ...lead, ...pm],
            message: `${GROUP_SUBJECT[code]} has failed QC ${fails} times.`,
          });
        }
      }
    }

    // Release approval waiting.
    if (status === 'AWAITING_APPROVAL') {
      const qc2Passes = PHASE1_BUNDLES.flatMap((code) =>
        reviews.filter(
          (r) =>
            r.bundle === code &&
            r.stage === 'QC2' &&
            r.result === 'PASS' &&
            r.attempt === currentAttempt(code, page.reviews),
        ),
      );
      const from =
        latest(qc2Passes.map((r) => r.at)) ??
        latest(applicable.filter((i) => itemType(i.code).phase !== 'P2').map((i) => i.doneAt));
      const waited = from ? since(dayOf(from)) : 0;
      if (waited > s.approvalPendingWd) {
        const own = new Set(phase1Implementers(page.items));
        add({
          rule: 'APPROVAL_PENDING',
          severity: 'WARNING',
          level: 0,
          ...at('page'),
          recipients: withCapability('release').filter((id) => !own.has(id)),
          message: `Ready for release approval for ${wd(waited)}.`,
        });
      }
    }

    // Starting soon without an assignee or a staging URL.
    const p1a = page.phases.P1A;
    const settled = page.approved || page.released;
    if (!settled && page.assigneeId === null && p1a?.baselineStart) {
      if (until(p1a.baselineStart) <= s.unassignedLeadWd) {
        add({
          rule: 'UNASSIGNED',
          severity: 'WARNING',
          level: 0,
          ...at('page'),
          recipients: [...lead],
          message: `Nobody is assigned; the plan ${p1a.baselineStart < today ? 'had it starting' : 'starts it'} ${shortDate(p1a.baselineStart)}.`,
        });
      }
    }
    const start = p1a?.plannedStart ?? p1a?.baselineStart ?? null;
    if (!page.released && page.assigneeId !== null && !page.hasStagingUrl && start) {
      if (until(start) <= s.missingStagingLeadWd) {
        add({
          rule: 'MISSING_STAGING',
          severity: 'WARNING',
          level: 0,
          ...at('page'),
          recipients: [page.assigneeId, ...lead],
          message: `No staging URL, and work ${start < today ? 'was due to start' : 'starts'} ${shortDate(start)}.`,
        });
      }
    }
  }

  for (const b of input.blockers) {
    const age = since(dayOf(b.raisedAt));
    const aged = age > s.blockerAgedWd;
    const critical = b.severity === 'CRITICAL';
    add({
      rule: 'BLOCKER_RAISED',
      severity: critical ? 'CRITICAL' : aged ? 'HIGH' : 'WARNING',
      level: aged ? 1 : 0,
      entityType: 'blocker',
      entityId: String(b.id),
      pageId: b.pageId,
      recipients: [...lead, b.ownerId, ...(critical ? pm : [])],
      message: `${critical ? 'Critical blocker' : 'Blocker'} open ${age > 0 ? `for ${wd(age)}` : 'since today'}: ${b.description}`,
    });
  }

  if (input.team) {
    const team = input.team;
    for (const w of team.workload) {
      const noCapacity = w.utilisationPct === null && w.remainingMin > 0;
      if (!noCapacity && (w.utilisationPct ?? 0) <= 100) continue;
      const high = noCapacity || (w.utilisationPct ?? 0) > s.overCapacityHighPct;
      const assumed = w.hoursConfirmed ? '' : ' (daily hours not confirmed)';
      add({
        rule: 'OVER_CAPACITY',
        severity: high ? 'HIGH' : 'WARNING',
        level: high ? 1 : 0,
        entityType: 'user',
        entityId: String(w.userId),
        pageId: null,
        recipients: [...lead],
        message: noCapacity
          ? `${w.name} has work left but no capacity before ${shortDate(team.windowEnd)}${assumed}.`
          : `${w.name} is at ${w.utilisationPct}% of capacity until ${shortDate(team.windowEnd)}${assumed}.`,
      });
    }
    const goLive = team.milestones.find((m) => m.code === GO_LIVE_MILESTONE);
    if (
      goLive &&
      !goLive.achieved &&
      team.projectedFinish &&
      team.projectedFinish > goLive.plannedDate
    ) {
      add({
        rule: 'MILESTONE_RISK',
        severity: 'HIGH',
        level: 0,
        entityType: 'milestone',
        entityId: goLive.code,
        pageId: null,
        recipients: [...lead, ...pm],
        message: `Projected finish ${shortDate(team.projectedFinish)} is after ${goLive.name} (${shortDate(goLive.plannedDate)})${team.projectionBasis === 'capacity' ? ', based on team capacity' : ''}.`,
      });
    }
    for (const m of team.milestones) {
      if (m.achieved || m.plannedDate >= today) continue;
      add({
        rule: 'GATE_OVERDUE',
        severity: 'WARNING',
        level: 0,
        entityType: 'milestone',
        entityId: m.code,
        pageId: null,
        recipients: [...lead],
        message: `${m.name} was planned for ${shortDate(m.plannedDate)} and is not marked achieved.`,
      });
    }
  }
  return out;
}

/**
 * Whether the last successful sweep is older than the schedule allows (PRD §10.3, FR-G.2): sweeps
 * run every 30 minutes on working days 08:00–20:00 and nightly at 01:00. Between 08:30 and 21:00
 * on a working day more than 65 minutes (two missed sweeps) is late; otherwise 26 hours.
 */
export function sweepIsLate(
  lastOk: Date | null,
  now: Date,
  timeZone: string,
  holidays: Holidays,
): boolean {
  if (!lastOk) return true;
  const [h, m] = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  })
    .format(now)
    .split(':')
    .map(Number);
  const minuteOfDay = h! * 60 + m!;
  const inHours =
    isWorkingDay(todayIn(now, timeZone), holidays) && minuteOfDay >= 510 && minuteOfDay < 1260;
  const ageMin = (now.getTime() - lastOk.getTime()) / 60_000;
  return ageMin > (inHours ? 65 : 26 * 60);
}

// ---------------------------------------------------------------- reconciliation (PRD §10.2)

export interface StoredAlert {
  id: number;
  rule: string;
  severity: Severity;
  level: number;
  entityType: string;
  entityId: string;
  recipients: readonly number[];
  message: string;
}

type Identity = { rule: string; entityType: string; entityId: string };

/** One open alert per rule and entity; the level is part of the stored dedupe key. */
export const alertIdentity = (a: Identity) => `${a.rule}|${a.entityType}|${a.entityId}`;
export const dedupeKey = (a: Identity & { level: number }) => `${alertIdentity(a)}|${a.level}`;

export interface AlertChanges {
  create: DesiredAlert[];
  /** Level, severity, recipients or wording changed. */
  update: { id: number; to: DesiredAlert; change: 'ESCALATED' | 'DEESCALATED' | null }[];
  /** Still true and unchanged: only `last_seen_at` moves. */
  unchanged: number[];
  /** No longer true (or a duplicate). */
  resolve: number[];
}

/**
 * Compares the open alerts with the desired set. Pass only the open alerts within the scope that
 * was evaluated (all of them for the sweep, a page's alerts after that page changed).
 */
export function reconcileAlerts(
  open: readonly StoredAlert[],
  desired: readonly DesiredAlert[],
): AlertChanges {
  const want = new Map<string, DesiredAlert>();
  for (const d of desired) if (!want.has(alertIdentity(d))) want.set(alertIdentity(d), d);

  const changes: AlertChanges = { create: [], update: [], unchanged: [], resolve: [] };
  const matched = new Set<string>();
  for (const o of [...open].sort((a, b) => a.id - b.id)) {
    const key = alertIdentity(o);
    const d = want.get(key);
    if (!d || matched.has(key)) {
      changes.resolve.push(o.id);
      continue;
    }
    matched.add(key);
    const same =
      o.level === d.level &&
      o.severity === d.severity &&
      o.message === d.message &&
      o.recipients.length === d.recipients.length &&
      [...o.recipients].sort((x, y) => x - y).every((id, i) => id === d.recipients[i]);
    if (same) changes.unchanged.push(o.id);
    else {
      const change = d.level > o.level ? 'ESCALATED' : d.level < o.level ? 'DEESCALATED' : null;
      changes.update.push({ id: o.id, to: d, change });
    }
  }
  for (const [key, d] of want) if (!matched.has(key)) changes.create.push(d);
  return changes;
}
