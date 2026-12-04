// Derived state of a page: QC bundle states, the exclusive page status, overlay flags and
// estimate totals (PRD §6, DATA_MODEL.md §3). Pure: the API stores the result in cache columns
// inside each write transaction and the nightly check recomputes it (ARCHITECTURE.md §7).
import {
  BUNDLE_TYPES,
  CHANGE_ITEM_TYPES,
  INPUT_TYPES,
  PAGE_QC_BUNDLE,
  WIP_LATER_ITEMS,
  WIP_QC_BUNDLE,
  type BundleCode,
  type ChangeItemType,
  type Gate,
  type InputKind,
  type Phase,
} from './catalogue';
import { workingDaysBetween, type Holidays, type IsoDate } from './calendar';
import {
  PAGE_FLAGS,
  type BundleState,
  type ItemStatus,
  type PageFlag,
  type PageStatus,
  type QcResult,
  type QcStage,
} from './statuses';

export interface ItemInput {
  code: string;
  status: ItemStatus;
  implementerId: number | null;
  /** Null means unestimated; never treated as zero. */
  estimateMin: number | null;
  doneAt: Date | null;
}

export interface QcReviewInput {
  id: number;
  bundle: BundleCode;
  stage: QcStage;
  attempt: number;
  result: QcResult;
  /** Set on an admin correction; the corrected review no longer counts (C35). */
  correctsId: number | null;
}

export interface PageInput {
  inScope: boolean;
  items: readonly ItemInput[];
  reviews: readonly QcReviewInput[];
  /** An active (not revoked) release approval exists. */
  approved: boolean;
  /** The page is part of a Phase-1 release event. */
  released: boolean;
  openBlockers: number;
  verifyExists: boolean;
  hasStagingUrl: boolean;
  /** Inputs from NPD and the agency that are on the page (INPUT_KINDS). */
  inputs: readonly InputKind[];
  dueDates: Partial<Record<Phase, IsoDate | null>>;
  /** Estimated QC-2 minutes per group (the overall page QC); remaining until it passes. */
  qc2EstimateMin?: Partial<Record<BundleCode, number | null>>;
}

export interface DeriveContext {
  today: IsoDate;
  holidays: Holidays;
  designInputsAchieved: boolean;
  /**
   * Whether Metas, URL, Schema and Imagery wait for NPD's / the agency's inputs to be on the page
   * (setting npd_inputs_gate). Off: the team records the inputs itself and marks the change Done.
   */
  npdGate?: boolean;
  /** "Due soon" window in working days (setting due_soon_wd, C26). */
  dueSoonWd: number;
}

export interface DerivedPage {
  status: PageStatus;
  bundleStates: Record<BundleCode, BundleState>;
  flags: PageFlag[];
  /** Largest number of working days any unfinished phase is overdue by; 0 if none. */
  overdueWd: number;
  p1EstimatedMin: number;
  p1DoneMin: number;
  remainingMinutes: number;
  unestimatedItems: number;
  /** When every applicable Phase-1 item became Done (latest done time), else null. */
  p1ImplCompleteAt: Date | null;
}

const ITEM_TYPES = new Map(CHANGE_ITEM_TYPES.map((t) => [t.code, t]));
const PHASE1_BUNDLES = BUNDLE_TYPES.filter((b) => b.decidesRelease).map((b) => b.code);
const POST_LIVE_BUNDLE = BUNDLE_TYPES.find((b) => !b.decidesRelease)!.code;
const BUNDLE_BY_CODE = new Map(BUNDLE_TYPES.map((b) => [b.code, b]));

export function itemType(code: string): ChangeItemType {
  const t = ITEM_TYPES.get(code);
  if (!t) throw new Error(`Unknown change item: ${code}`);
  return t;
}

const applicable = (items: readonly ItemInput[]) => items.filter((i) => i.status !== 'NA');
const isPhase1 = (i: ItemInput) => itemType(i.code).phase !== 'P2';

/**
 * The items a group's QC looks at: its own items, except the overall page QC (QC-2), which
 * covers every Phase-1 item, nomenclature included.
 */
export function coveredItems<T extends ItemInput>(bundle: BundleCode, items: readonly T[]): T[] {
  if (bundle === PAGE_QC_BUNDLE) return items.filter(isPhase1);
  // The WIP check looks at every Phase-1 change except the ones made after it (I111).
  if (bundle === WIP_QC_BUNDLE) return items.filter((i) => isPhase1(i) && !isLater(i));
  return items.filter((i) => itemType(i.code).bundle === bundle);
}
const isLater = (i: ItemInput) => WIP_LATER_ITEMS.includes(i.code);
/** The current attempt of a group has a pass at every one of its QC stages. */
function passedNow(bundle: BundleCode, reviews: readonly QcReviewInput[]): boolean {
  const attempt = currentAttempt(bundle, reviews);
  const passed = new Set(
    effectiveReviews(reviews)
      .filter((r) => r.bundle === bundle && r.attempt === attempt && r.result === 'PASS')
      .map((r) => r.stage),
  );
  return BUNDLE_BY_CODE.get(bundle)!.stages.every((stage) => passed.has(stage));
}

/**
 * The WIP check (I111): an early QC-2 of the page while module changes and imagery are still to
 * come, so the client can see the work in progress. It exists only while it is useful: a page
 * with no such later work, or whose later work was finished without it, goes straight to its
 * overall QC-2 (`NA`). Once passed it stays passed; what changes afterwards is checked by the
 * overall QC-2.
 */
function wipCheckState(
  items: readonly ItemInput[],
  reviews: readonly QcReviewInput[],
): BundleState {
  const covered = applicable(coveredItems(WIP_QC_BUNDLE, items));
  const later = applicable(items.filter(isLater));
  if (later.length === 0 || covered.length === 0) return 'NA';
  if (covered.some((i) => i.status === 'REWORK')) return 'REWORK';
  const done = covered.every((i) => i.status === 'DONE');
  if (done && passedNow(WIP_QC_BUNDLE, reviews)) return 'PASSED';
  if (later.every((i) => i.status === 'DONE')) return 'NA';
  if (!done) return 'NOT_READY';
  const first = bundleState('B1', items, reviews);
  return first === 'PASSED' || first === 'NA' ? 'AWAITING_QC2' : 'NOT_READY';
}
const passedOrNa = (s: BundleState) => s === 'PASSED' || s === 'NA';

/** Reviews that still count: those not superseded by an admin correction. */
export function effectiveReviews<T extends QcReviewInput>(reviews: readonly T[]): T[] {
  const superseded = new Set(reviews.map((r) => r.correctsId).filter((id) => id !== null));
  return reviews.filter((r) => !superseded.has(r.id));
}

/** The current QC attempt for a bundle: 1, plus one for every failed review that still counts. */
export function currentAttempt(bundle: BundleCode, reviews: readonly QcReviewInput[]): number {
  return (
    1 + effectiveReviews(reviews).filter((r) => r.bundle === bundle && r.result === 'FAIL').length
  );
}

export function bundleState(
  bundle: BundleCode,
  items: readonly ItemInput[],
  reviews: readonly QcReviewInput[],
): BundleState {
  if (bundle === WIP_QC_BUNDLE) return wipCheckState(items, reviews);
  const type = BUNDLE_BY_CODE.get(bundle)!;
  const own = applicable(items.filter((i) => itemType(i.code).bundle === bundle));
  if (own.length === 0 && bundle !== PAGE_QC_BUNDLE) return 'NA';
  const covered = applicable(coveredItems(bundle, items));
  if (covered.length === 0) return 'NA';
  if (covered.some((i) => i.status === 'REWORK')) return 'REWORK';
  if (!covered.every((i) => i.status === 'DONE')) return 'NOT_READY';
  // The overall page QC starts once the nomenclature group has passed its QC-1.
  if (bundle === PAGE_QC_BUNDLE) {
    const first = bundleState('B1', items, reviews);
    if (first !== 'PASSED' && first !== 'NA') return 'NOT_READY';
  }
  if (type.stages.length === 0) return 'PASSED';

  const attempt = currentAttempt(bundle, reviews);
  const passed = new Set(
    effectiveReviews(reviews)
      .filter((r) => r.bundle === bundle && r.attempt === attempt && r.result === 'PASS')
      .map((r) => r.stage),
  );
  const next = type.stages.find((stage) => !passed.has(stage));
  if (!next) return 'PASSED';
  return next === 'QC1' ? 'AWAITING_QC1' : 'AWAITING_QC2';
}

export function bundleStates(
  items: readonly ItemInput[],
  reviews: readonly QcReviewInput[],
): Record<BundleCode, BundleState> {
  return Object.fromEntries(
    BUNDLE_TYPES.map((b) => [b.code, bundleState(b.code, items, reviews)]),
  ) as Record<BundleCode, BundleState>;
}

/** Exclusive page status: the first matching rule of PRD §6.3 wins. */
export function pageStatus(
  page: Pick<PageInput, 'inScope' | 'items' | 'approved' | 'released'>,
  states: Record<BundleCode, BundleState>,
): PageStatus {
  if (!page.inScope) return 'OUT_OF_SCOPE';
  if (page.released)
    return passedOrNa(states[POST_LIVE_BUNDLE]) ? 'POST_RELEASE_VERIFIED' : 'RELEASED';
  if (page.approved) return 'APPROVED';

  const p1 = PHASE1_BUNDLES.map((b) => states[b]);
  if (p1.every(passedOrNa)) return 'AWAITING_APPROVAL';
  if (p1.includes('REWORK')) return 'REWORK';

  const work = applicable(page.items).filter(isPhase1);
  if (work.length > 0 && work.every((i) => i.status === 'DONE')) {
    return passedOrNa(states.B1) ? 'AWAITING_QC2' : 'AWAITING_QC1';
  }
  if (states.B1 === 'AWAITING_QC1') return 'AWAITING_QC1';
  // The work in progress is ready for its early QC-2, with module changes and imagery to come.
  if (states[WIP_QC_BUNDLE] === 'AWAITING_QC2') return 'AWAITING_QC2';
  const started = page.items.some(
    (i) => isPhase1(i) && (i.status === 'IN_PROGRESS' || i.status === 'DONE'),
  );
  return started ? 'IN_PROGRESS' : 'NOT_STARTED';
}

export interface GateContext {
  designInputsAchieved: boolean;
  released: boolean;
  inputs: readonly InputKind[];
  /** See DeriveContext.npdGate; defaults to on. */
  npdGate?: boolean;
}

/** Inputs an item still waits for; empty when it can start, or when the NPD gate is off. */
export function missingInputs(
  type: ChangeItemType,
  inputs: readonly InputKind[],
  npdGate = true,
): InputKind[] {
  if (!npdGate) return [];
  return type.needs.filter((k) => !inputs.includes(k));
}

/** Whether an item may start (FR-E.9): its milestone gate is open and its inputs are in. */
export function gateOpen(type: ChangeItemType, ctx: GateContext): boolean {
  switch (type.gate) {
    case 'NONE':
      return true;
    case 'DESIGN':
      return ctx.designInputsAchieved;
    case 'NPD':
      return missingInputs(type, ctx.inputs, ctx.npdGate).length === 0;
    case 'RELEASED':
      return ctx.released;
    case 'RELEASED_AND_NPD':
      return ctx.released && missingInputs(type, ctx.inputs, ctx.npdGate).length === 0;
  }
}

/** Why an item can't start yet, in words ("Waiting for NPD: meta title, schema"), or null. */
export function waitingReason(type: ChangeItemType, ctx: GateContext): string | null {
  if (gateOpen(type, ctx)) return null;
  if (type.gate === 'DESIGN') return 'Waiting for the design inputs milestone';
  if (type.gate === 'RELEASED' || (type.gate === 'RELEASED_AND_NPD' && !ctx.released)) {
    return 'Waiting for the page to go live';
  }
  const missing = missingInputs(type, ctx.inputs, ctx.npdGate);
  const from = [...new Set(missing.map((k) => INPUT_TYPES[k].from))];
  const names = missing.map((k) => {
    const label = INPUT_TYPES[k].label;
    return label[0]!.toLowerCase() + label.slice(1);
  });
  return `Waiting for ${from.join(' and ')}: ${names.join(', ')}`;
}

/** A phase is finished when every applicable item in it is Done (vacuously true if none). */
export function phaseFinished(phase: Phase, items: readonly ItemInput[]): boolean {
  return applicable(items)
    .filter((i) => itemType(i.code).phase === phase)
    .every((i) => i.status === 'DONE');
}

/** People who implemented items a group's QC covers — they may not QC-2 it (PRD §2.3). */
export function bundleImplementers(bundle: BundleCode, items: readonly ItemInput[]): number[] {
  return uniqueIds(coveredItems(bundle, items));
}

/** People who implemented any Phase-1 item — they may not approve the page for release. */
export function phase1Implementers(items: readonly ItemInput[]): number[] {
  return uniqueIds(items.filter(isPhase1));
}

function uniqueIds(items: readonly ItemInput[]): number[] {
  return [...new Set(items.map((i) => i.implementerId).filter((id): id is number => id !== null))];
}

export function derivePage(page: PageInput, ctx: DeriveContext): DerivedPage {
  const states = bundleStates(page.items, page.reviews);
  const status = pageStatus(page, states);
  const open = applicable(page.items).filter((i) => i.status !== 'DONE');

  const flags = new Set<PageFlag>();
  let overdueWd = 0;
  if (page.inScope) {
    if (page.openBlockers > 0) flags.add('BLOCKED');
    for (const [phase, due] of Object.entries(page.dueDates) as [Phase, IsoDate | null][]) {
      if (!due || phaseFinished(phase, page.items)) continue;
      if (due < ctx.today) {
        flags.add('OVERDUE');
        overdueWd = Math.max(overdueWd, workingDaysBetween(due, ctx.today, ctx.holidays));
      } else if (workingDaysBetween(ctx.today, due, ctx.holidays) <= ctx.dueSoonWd) {
        flags.add('DUE_SOON');
      }
    }
    const gated = (g: Gate) => open.some((i) => itemType(i.code).gate === g);
    if (!ctx.designInputsAchieved && gated('DESIGN')) flags.add('GATED_DESIGN');
    // Waiting for NPD or the agency: an open item whose inputs aren't all on the page yet.
    if (open.some((i) => missingInputs(itemType(i.code), page.inputs, ctx.npdGate).length > 0)) {
      flags.add('GATED_NPD');
    }
    if (page.verifyExists) flags.add('VERIFY');
    if (!page.hasStagingUrl && !page.released) flags.add('NO_STAGING');
  }
  // A page that is overdue on one phase and due soon on another is shown as overdue only.
  if (flags.has('OVERDUE')) flags.delete('DUE_SOON');

  const p1 = applicable(page.items).filter(isPhase1);
  const sum = (items: ItemInput[]) => items.reduce((n, i) => n + (i.estimateMin ?? 0), 0);
  const p1EstimatedMin = sum(p1);
  const p1DoneMin = sum(p1.filter((i) => i.status === 'DONE'));
  const qcRemaining = PHASE1_BUNDLES.filter((b) => !passedOrNa(states[b])).reduce(
    (n, b) => n + (page.qc2EstimateMin?.[b] ?? 0),
    0,
  );
  const p1Done = p1.length > 0 && p1.every((i) => i.status === 'DONE');
  const doneTimes = p1.map((i) => i.doneAt?.getTime()).filter((t): t is number => t !== undefined);

  return {
    status,
    bundleStates: states,
    flags: PAGE_FLAGS.filter((f) => flags.has(f)),
    overdueWd,
    p1EstimatedMin,
    p1DoneMin,
    remainingMinutes: p1EstimatedMin - p1DoneMin + qcRemaining,
    unestimatedItems: p1.filter((i) => i.status !== 'DONE' && i.estimateMin === null).length,
    p1ImplCompleteAt: p1Done && doneTimes.length > 0 ? new Date(Math.max(...doneTimes)) : null,
  };
}
