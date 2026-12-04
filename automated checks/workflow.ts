// Workflow commands on a page: item status changes, QC results, release approval (PRD §3.5,
// §6.1–§6.4, FR-E.1–E.10). Pure checks: the API loads the page, calls these inside its write
// transaction, and refuses with the reason when a check fails. Who may act is decided separately
// by `permissions.ts`; these rules decide whether the action makes sense for the page right now.
import {
  BUNDLE_TYPES,
  PAGE_QC_BUNDLE,
  WIP_LATER_ITEMS,
  WIP_QC_BUNDLE,
  type BundleCode,
  type InputKind,
} from './catalogue';
import {
  bundleState,
  coveredItems,
  currentAttempt,
  effectiveReviews,
  waitingReason,
  itemType,
  pageStatus,
  bundleStates,
  type ItemInput,
  type QcReviewInput,
} from './status';
import {
  PAGE_STATUS_LABELS,
  type BundleState,
  type ItemStatus,
  type QcResult,
  type QcStage,
} from './statuses';

export interface WorkflowPage {
  inScope: boolean;
  items: readonly ItemInput[];
  reviews: readonly QcReviewInput[];
  approved: boolean;
  released: boolean;
  /** Inputs from NPD and the agency that are on the page. */
  inputs: readonly InputKind[];
  /** The client's decision on the page's current release approval (C38); null or absent = none. */
  clientDecision?: ClientDecision | null;
}

export const CLIENT_DECISIONS = ['APPROVED', 'CHANGES_REQUESTED'] as const;
export type ClientDecision = (typeof CLIENT_DECISIONS)[number];

/** Where the client's review stands, for the Sheet's "Client's approval" column. */
export type ClientState = 'NOT_READY' | 'WAITING' | ClientDecision;
export const CLIENT_STATE_LABELS: Record<ClientState, string> = {
  NOT_READY: 'Not yet',
  WAITING: 'Waiting for client',
  APPROVED: 'Approved',
  CHANGES_REQUESTED: 'Changes requested',
};

/**
 * The client reviews a page once Markivis has approved it for release, and their decision belongs
 * to that approval: revoking it (to change the page) puts the client back to waiting.
 */
export function clientState(page: WorkflowPage): ClientState {
  if (!page.approved) return 'NOT_READY';
  return page.clientDecision ?? 'WAITING';
}

export interface WorkflowContext {
  designInputsAchieved: boolean;
}

export type Check<T = object> = ({ ok: true } & T) | { ok: false; reason: string };
const no = (reason: string): { ok: false; reason: string } => ({ ok: false, reason });

/** Statuses a person can set. Rework Required is set only by a failed QC (FR-E.3). */
export const SETTABLE_ITEM_STATUSES = ['NOT_STARTED', 'IN_PROGRESS', 'DONE', 'NA'] as const;
export type SettableItemStatus = (typeof SETTABLE_ITEM_STATUSES)[number];

export const ITEM_STATUS_LABELS: Record<ItemStatus, string> = {
  NOT_STARTED: 'Not started',
  IN_PROGRESS: 'In progress',
  DONE: 'Done',
  NA: 'Not applicable',
  REWORK: 'Rework required',
};

export const BUNDLE_STATE_LABELS: Record<BundleState, string> = {
  NOT_READY: 'Not ready',
  AWAITING_QC1: 'Awaiting QC-1',
  AWAITING_QC2: 'Awaiting QC-2',
  PASSED: 'Passed',
  REWORK: 'Rework required',
  NA: 'Not applicable',
};

const BUNDLE_NAMES = new Map(BUNDLE_TYPES.map((b) => [b.code, b.name]));
const HAS_QC = new Set(BUNDLE_TYPES.filter((b) => b.stages.length > 0).map((b) => b.code));

/** Whether an item may change to `to` (status changes only; logging time is always allowed). */
export function checkItemChange(
  page: WorkflowPage,
  code: string,
  to: ItemStatus,
  ctx: WorkflowContext,
): Check {
  const type = itemType(code);
  const item = page.items.find((i) => i.code === code);
  if (!item) return no(`This page has no ${type.name} item.`);
  if (!page.inScope) return no('This page is out of scope.');
  if (to === item.status) return no(`${type.name} is already ${ITEM_STATUS_LABELS[to]}.`);
  if (to === 'REWORK') return no('Rework is set only by a failed QC.');

  const phase1 = type.phase !== 'P2';
  if (phase1 && page.released) return no('The page is released; its Phase-1 items are final.');
  if (phase1 && page.approved) {
    return no('The page is approved for release. Revoke the approval before changing it.');
  }

  // Once a group is in or through QC, changing an item would leave a stale pass; a failed QC
  // reopens just the items it tags.
  const name = BUNDLE_NAMES.get(type.bundle)!;
  const state = bundleState(type.bundle, page.items, page.reviews);
  const pageQc = bundleState(PAGE_QC_BUNDLE, page.items, page.reviews);
  if (HAS_QC.has(type.bundle) && state === 'PASSED') {
    return no(`${name} has passed its QC. Its items change only if a QC fails.`);
  }
  if (phase1 && (pageQc === 'AWAITING_QC2' || pageQc === 'PASSED') && item.status !== 'REWORK') {
    return no(
      pageQc === 'PASSED'
        ? 'The page has passed QC-2. Its items are final.'
        : 'The page is waiting for its overall QC-2. Items change only if QC fails.',
    );
  }
  // The WIP check (I111) holds what it looks at; module changes and imagery stay open.
  const wipQc = bundleState(WIP_QC_BUNDLE, page.items, page.reviews);
  if (
    phase1 &&
    !WIP_LATER_ITEMS.includes(code) &&
    (wipQc === 'AWAITING_QC2' || wipQc === 'PASSED') &&
    item.status !== 'REWORK'
  ) {
    return no(
      wipQc === 'PASSED'
        ? 'The page has passed its WIP QC-2. A QC-2 reviewer sends this change back if it has to change.'
        : 'The page is waiting for its WIP QC-2. Items change only if QC fails.',
    );
  }

  if (item.status === 'REWORK' && (to === 'NA' || to === 'NOT_STARTED')) {
    return no('This item failed QC. Fix it and set it to In progress or Done.');
  }
  const waiting =
    to === 'IN_PROGRESS' || to === 'DONE'
      ? waitingReason(type, { ...ctx, released: page.released, inputs: page.inputs })
      : null;
  if (waiting) return no(`${type.name} can't start yet. ${waiting}.`);
  return { ok: true };
}

/** Applicable items of a bundle that "mark all done" would change (FR-E.10). */
export function bundleItemsToComplete(page: WorkflowPage, bundle: BundleCode): string[] {
  return page.items
    .filter((i) => itemType(i.code).bundle === bundle && i.status !== 'NA' && i.status !== 'DONE')
    .map((i) => i.code);
}

export interface QcInput {
  bundle: BundleCode;
  stage: QcStage;
  result: QcResult;
  comments: string;
  failedItems: readonly string[];
}

/** Whether a QC result can be recorded now, and for which attempt (FR-E.3, PRD §6.2). */
export function checkQc(page: WorkflowPage, qc: QcInput): Check<{ attempt: number }> {
  if (!page.inScope) return no('This page is out of scope.');
  const type = BUNDLE_TYPES.find((b) => b.code === qc.bundle)!;
  if (!type.stages.includes(qc.stage)) {
    return no(
      type.stages.length === 0
        ? `${type.name} has no QC.`
        : `${type.name} is checked at ${type.stages.map((x) => (x === 'QC1' ? 'QC-1' : 'QC-2')).join(' and ')} only.`,
    );
  }
  const state = bundleState(qc.bundle, page.items, page.reviews);
  const wanted: BundleState = qc.stage === 'QC1' ? 'AWAITING_QC1' : 'AWAITING_QC2';
  // A WIP check that has passed can still send changes back (the client asked for them), until
  // the page is in its overall QC-2. The earlier pass then no longer counts.
  const sendBack = qc.bundle === WIP_QC_BUNDLE && state === 'PASSED' && qc.result === 'FAIL';
  if (sendBack) {
    const stop = wipSendBackProblem(page);
    if (stop) return no(stop);
  } else if (state !== wanted) {
    if (qc.bundle === WIP_QC_BUNDLE && state === 'NOT_READY') {
      return no(
        'The WIP QC-2 starts once every change except module changes and imagery is done and nomenclature has passed QC-1.',
      );
    }
    if (qc.bundle === WIP_QC_BUNDLE && state === 'NA') {
      return no(
        'This page has no WIP check: it has no module or imagery work left to do, so it goes to its overall QC-2.',
      );
    }
    if (qc.stage === 'QC2' && state === 'NOT_READY') {
      return no('QC-2 starts once every Phase-1 item is done and nomenclature has passed QC-1.');
    }
    return no(
      `${type.name} is ${BUNDLE_STATE_LABELS[state].toLowerCase()}, not ${BUNDLE_STATE_LABELS[wanted].toLowerCase()}.`,
    );
  }
  if (qc.result === 'FAIL') {
    if (!qc.comments.trim()) return no('Say what failed in the comments.');
    if (qc.failedItems.length === 0) return no('Tag the items that failed.');
    const applicable = new Set(
      coveredItems(qc.bundle, page.items)
        .filter((i) => i.status !== 'NA')
        .map((i) => i.code),
    );
    const wrong = qc.failedItems.filter((c) => !applicable.has(c));
    if (wrong.length) return no(`Not an item this QC checks: ${wrong.join(', ')}.`);
    if (new Set(qc.failedItems).size !== qc.failedItems.length)
      return no('An item is tagged twice.');
  }
  return { ok: true, attempt: currentAttempt(qc.bundle, page.reviews) };
}

/**
 * Why a passed WIP check can't send changes back now, or null (I111). It can while the page is
 * between its WIP check and its overall QC-2; after that the overall QC-2 sends changes back.
 */
export function wipSendBackProblem(page: WorkflowPage): string | null {
  if (!page.inScope) return 'This page is out of scope.';
  if (page.released) return 'The page is released.';
  if (page.approved) return 'The page is approved for release. Revoke the approval first.';
  if (bundleState(WIP_QC_BUNDLE, page.items, page.reviews) !== 'PASSED') {
    return 'The WIP check has not passed.';
  }
  const pageQc = bundleState(PAGE_QC_BUNDLE, page.items, page.reviews);
  if (pageQc === 'AWAITING_QC2' || pageQc === 'PASSED') {
    return 'The page is in its overall QC-2, which sends changes back from here.';
  }
  return null;
}

/** Whether the page can be approved for release now (FR-E.5, FR-E.6). */
export function checkApproval(page: WorkflowPage): Check {
  const status = pageStatus(page, bundleStates(page.items, page.reviews));
  if (status === 'AWAITING_APPROVAL') return { ok: true };
  return no(`The page is ${PAGE_STATUS_LABELS[status].toLowerCase()}, not awaiting approval.`);
}

export function checkRevoke(page: WorkflowPage, reason: string): Check {
  if (!page.approved) return no('The page has no active approval.');
  if (page.released) return no('The page is released; its approval can no longer be revoked.');
  if (!reason.trim()) return no('Give a reason for revoking the approval.');
  return { ok: true };
}

/** Whether the page can be included in a Phase-1 release event (PRD §6.4, R7, C38). */
export function checkRelease(page: WorkflowPage): Check {
  if (page.released) return no('The page is already released.');
  if (!page.approved) return no('The page is not approved for release.');
  if (page.clientDecision === 'CHANGES_REQUESTED') return no('The client asked for changes.');
  if (page.clientDecision !== 'APPROVED') return no("Waiting for the client's approval.");
  return { ok: true };
}

/**
 * Whether the client's decision can be recorded now (C38). A comment can be added any time;
 * a decision needs a Markivis approval to decide on, and asking for changes needs to say which.
 */
export function checkClientDecision(
  page: WorkflowPage,
  decision: ClientDecision,
  comment: string,
): Check {
  if (!page.inScope) return no('The page is out of scope.');
  if (page.released) return no('The page is released.');
  if (!page.approved) {
    return no('The client reviews the page once Markivis has approved it for release.');
  }
  if (page.clientDecision === decision) {
    return no(`The client's decision is already "${CLIENT_STATE_LABELS[decision]}".`);
  }
  if (decision === 'CHANGES_REQUESTED' && !comment.trim()) {
    return no('Say what the client wants changed.');
  }
  return { ok: true };
}

export interface QcCorrection {
  reviewId: number;
  result: QcResult;
  failedItems: readonly string[];
  reason: string;
}

/**
 * Whether an admin may correct a recorded QC result (C35), and what it does to the items. The
 * correcting record supersedes the original (same stage and attempt). Only the latest result on
 * the bundle can be corrected, because later results depend on it, and not once the page is
 * approved or released. Items the original fail sent back and the correction doesn't are restored
 * to Done if still in rework; items the correction newly tags go to rework.
 */
export function checkQcCorrection(
  page: WorkflowPage,
  reviews: readonly (QcReviewInput & { failedItemCodes: readonly string[] })[],
  c: QcCorrection,
): Check<{ restore: string[]; rework: string[] }> {
  const original = reviews.find((r) => r.id === c.reviewId);
  if (!original) return no('No such QC result on this page.');
  const effective = effectiveReviews(reviews);
  if (!effective.some((r) => r.id === original.id)) {
    return no('This result has already been corrected; correct the correction instead.');
  }
  const latest = effective
    .filter((r) => r.bundle === original.bundle)
    .sort((a, b) => b.id - a.id)[0];
  if (latest!.id !== original.id) {
    return no(
      `Only the latest QC result on ${original.bundle} can be corrected; later results depend on it.`,
    );
  }
  if (page.approved || page.released) {
    return no('The page is approved or released; revoke the approval before correcting QC.');
  }
  if (!c.reason.trim()) return no('Say why the result is being corrected.');

  const tagged = c.result === 'FAIL' ? [...c.failedItems] : [];
  if (c.result === 'FAIL') {
    if (tagged.length === 0) return no('Tag the items that failed.');
    if (new Set(tagged).size !== tagged.length) return no('An item is tagged twice.');
    const inBundle = new Map(
      coveredItems(original.bundle, page.items)
        .filter((i) => i.status !== 'NA')
        .map((i) => [i.code, i]),
    );
    const wrong = tagged.filter((code) => !inBundle.has(code));
    if (wrong.length) return no(`Not an item this QC checks: ${wrong.join(', ')}.`);
  }
  const before = new Set(original.result === 'FAIL' ? original.failedItemCodes : []);
  const same =
    c.result === original.result &&
    tagged.length === before.size &&
    tagged.every((code) => before.has(code));
  if (same) return no('The correction is the same as the recorded result.');

  const status = new Map(page.items.map((i) => [i.code, i.status]));
  const rework = tagged.filter((code) => !before.has(code));
  const notDone = rework.find((code) => status.get(code) !== 'DONE');
  if (notDone)
    return no(`${itemType(notDone).name} isn't done, so it can't be sent back for rework.`);
  const restore = [...before].filter(
    (code) => !tagged.includes(code) && status.get(code) === 'REWORK',
  );
  return { ok: true, restore, rework };
}
