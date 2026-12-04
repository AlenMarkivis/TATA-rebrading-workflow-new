// The design team module (D1, D1b): the Resource Hub assets from the HubSpot assets sheet ("All
// Resources" tab), one design task per file an asset has, its checklist of rebrand changes, and the
// journey QC-1 (the designer) → QC-2 (another lead) → the client's approval → uploaded to HubSpot.
// The design team is separate from the page team: leads (`design_lead`) assign and do QC-2;
// executors (`design`) do the work. Pure; the API stores and enforces, the web app mirrors.
import type { IsoDate } from './calendar';
import type { Capability } from './catalogue';
import { has, type Actor } from './permissions';

/** What the design team makes for an asset, in the order shown. */
export const DESIGN_TASK_KINDS = ['IMAGE', 'PDF', 'POSTER'] as const;
export type DesignTaskKind = (typeof DESIGN_TASK_KINDS)[number];

export const DESIGN_TASK_LABELS: Record<DesignTaskKind, string> = {
  IMAGE: 'Featured image',
  PDF: 'PDF',
  POSTER: 'Video poster',
};

/**
 * The rebrand changes every design task is checked against, like the page checklist (D1b). The
 * designer marks each Done or N/A; QC-1 and QC-2 check them and send failed ones back as rework.
 */
export const DESIGN_ITEMS = [
  { code: 'LOGO', label: 'Logo' },
  { code: 'COLOURS', label: 'Brand colours' },
  { code: 'TYPOGRAPHY', label: 'Typography' },
  { code: 'IMAGERY', label: 'Imagery and icons' },
  { code: 'NAMING', label: 'Names and wording' },
] as const;
export type DesignItemCode = (typeof DESIGN_ITEMS)[number]['code'];
export const DESIGN_ITEM_CODES = DESIGN_ITEMS.map((i) => i.code) as DesignItemCode[];
export const DESIGN_ITEM_LABELS = Object.fromEntries(
  DESIGN_ITEMS.map((i) => [i.code, i.label]),
) as Record<DesignItemCode, string>;

export const DESIGN_ITEM_STATUSES = ['NOT_STARTED', 'DONE', 'NA', 'REWORK'] as const;
export type DesignItemStatus = (typeof DESIGN_ITEM_STATUSES)[number];
export const DESIGN_ITEM_STATUS_LABELS: Record<DesignItemStatus, string> = {
  NOT_STARTED: 'Not started',
  DONE: 'Done',
  NA: 'N/A',
  REWORK: 'Rework',
};

/** Where a task stands, in order. Derived by `designTaskStatus`, never set by hand. */
export const DESIGN_STATUSES = [
  'NOT_STARTED',
  'IN_PROGRESS',
  'REWORK',
  'AWAITING_QC1',
  'AWAITING_QC2',
  'AWAITING_CLIENT',
  'CLIENT_APPROVED',
  'UPLOADED',
  'DISCARDED',
] as const;
export type DesignStatus = (typeof DESIGN_STATUSES)[number];

export const DESIGN_STATUS_LABELS: Record<DesignStatus, string> = {
  NOT_STARTED: 'Not started',
  IN_PROGRESS: 'In progress',
  REWORK: 'Rework',
  AWAITING_QC1: 'Awaiting QC-1',
  AWAITING_QC2: 'Awaiting QC-2',
  AWAITING_CLIENT: 'With the client',
  CLIENT_APPROVED: 'Client approved',
  UPLOADED: 'Uploaded to HubSpot',
  DISCARDED: 'Discarded',
};

/** Approved by the client or uploaded: the design work is finished. */
export const isDesignDone = (status: DesignStatus) =>
  status === 'CLIENT_APPROVED' || status === 'UPLOADED';

/** The files an asset has in the sheet; each one is a task. */
export interface AssetFiles {
  featuredImage: string | null;
  pdfLink: string | null;
  videoUrl: string | null;
  videoPoster: string | null;
}

/** The tasks an asset needs: its featured image, its PDF, and a poster for a video. */
export function designTaskKinds(asset: AssetFiles): DesignTaskKind[] {
  const kinds: DesignTaskKind[] = [];
  if (asset.featuredImage) kinds.push('IMAGE');
  if (asset.pdfLink) kinds.push('PDF');
  if (asset.videoUrl || asset.videoPoster) kinds.push('POSTER');
  return kinds;
}

// ---------------------------------------------------------------- who

const DESIGN_CAPABILITIES: readonly Capability[] = ['design', 'design_lead'];

export const isDesignLead = (actor: Actor) => has(actor, 'design_lead');
export const isDesignMember = (actor: Actor) => has(actor, 'design') || isDesignLead(actor);

/** Design capabilities and nothing else. */
export const onlyDesignCapabilities = (caps: readonly Capability[]) =>
  caps.length > 0 && caps.every((c) => DESIGN_CAPABILITIES.includes(c));

/** A design team member with nothing else: sees the design module only (D1). */
export const isDesignOnly = (actor: Actor) =>
  isDesignMember(actor) && onlyDesignCapabilities(actor.capabilities);

/** The design module is open to the design team and, read-only, to the tracker's admins. */
export const canViewDesign = (actor: Actor) => isDesignMember(actor) || has(actor, 'admin');

/** Leads and admins see every asset; an executor sees the assets they have tasks on. */
export const seesAllDesign = (actor: Actor) => isDesignLead(actor) || has(actor, 'admin');

/** Assigning, importing the sheet and managing the team are a lead's. */
export const canManageDesign = (actor: Actor) => isDesignLead(actor);

/** The client reviewer (S4), who approves design work after QC-2 (D1b). */
const isClientActor = (actor: Actor) => has(actor, 'client');

// ---------------------------------------------------------------- where a task stands

const filled = (s: string | null | undefined) => (s ?? '').trim() !== '';

/** What a task's status is derived from. The flags belong to the current revision round. */
export interface DesignTaskState {
  items: readonly { code: DesignItemCode; status: DesignItemStatus }[];
  fileUrl: string | null;
  /** 1, plus one for every failed QC, client change request or reopening. */
  round: number;
  qc1Passed: boolean;
  qc2Passed: boolean;
  clientApproved: boolean;
  uploaded: boolean;
  /** The client discarded the file: it is not needed (0.22.0). Restored by a lead. */
  discarded?: boolean;
}

/** Every change done or N/A, and the new file linked: ready for the designer's QC-1. */
export const designWorkComplete = (s: Pick<DesignTaskState, 'items' | 'fileUrl'>) =>
  s.items.length > 0 &&
  s.items.every((i) => i.status === 'DONE' || i.status === 'NA') &&
  filled(s.fileUrl);

/** The task's status, first match wins. */
export function designTaskStatus(s: DesignTaskState): DesignStatus {
  if (s.discarded) return 'DISCARDED';
  if (s.uploaded) return 'UPLOADED';
  if (s.clientApproved) return 'CLIENT_APPROVED';
  if (s.qc2Passed) return 'AWAITING_CLIENT';
  if (s.qc1Passed) return 'AWAITING_QC2';
  if (designWorkComplete(s)) return 'AWAITING_QC1';
  if (s.round > 1 || s.items.some((i) => i.status === 'REWORK')) return 'REWORK';
  if (s.items.some((i) => i.status !== 'NOT_STARTED') || filled(s.fileUrl)) return 'IN_PROGRESS';
  return 'NOT_STARTED';
}

/** While the work is open, the checklist can change; once QC-1 has passed it can't. */
const OPEN: readonly DesignStatus[] = ['NOT_STARTED', 'IN_PROGRESS', 'REWORK', 'AWAITING_QC1'];
/** The design team can still swap the file link while the task waits for QC-2 (0.16.2). */
const LINK_OPEN: readonly DesignStatus[] = [...OPEN, 'AWAITING_QC2'];

export interface DesignTaskRef {
  status: DesignStatus;
  assigneeId: number | null;
  /** QC-2 has passed in some round, so the client can see the task. */
  sentToClient: boolean;
  /** The current file is used unchanged (I107). */
  asIs?: boolean;
  /** What the client chose for an old file (0.23.0): keep it as it is, or have it redesigned. */
  clientChoice?: ClientChoice | null;
}

/** The client's choice for a file from before the cut-off year (0.23.0). */
export const CLIENT_CHOICES = ['AS_IS', 'REDESIGN'] as const;
export type ClientChoice = (typeof CLIENT_CHOICES)[number];
export const CLIENT_CHOICE_LABELS: Record<ClientChoice, string> = {
  AS_IS: 'Use as it is',
  REDESIGN: 'Redesign',
};

/** Why `actor` can't change the checklist or file link now, or null. */
export function designWorkProblem(actor: Actor, task: DesignTaskRef): string | null {
  if (!actor.active) return 'Your account is deactivated.';
  if (task.status === 'DISCARDED') return 'This task is discarded: a lead can restore it.';
  if (!isDesignMember(actor)) return 'Only the design team can work on design tasks.';
  if (task.assigneeId === null) return 'Assign this task to someone first.';
  if (task.assigneeId !== actor.id && !isDesignLead(actor)) {
    return 'Only the assigned designer or a lead can do this.';
  }
  return OPEN.includes(task.status)
    ? null
    : 'The work is locked once QC-1 has passed; a lead can reopen it.';
}

/**
 * Why `actor` can't save or change a task's file link now, or null (0.16.2). The assigned
 * designer or a lead until QC-2 has passed, so a wrong or newer file can still be swapped in
 * after the designer's own QC-1; an admin at any stage, also after QC-2, the client's approval
 * and the upload. The checklist keeps its own rule (`designWorkProblem`).
 */
export function designFileProblem(actor: Actor, task: DesignTaskRef): string | null {
  if (!actor.active) return 'Your account is deactivated.';
  if (task.status === 'DISCARDED') return 'This task is discarded: a lead can restore it.';
  const admin = has(actor, 'admin');
  if (!admin && !isDesignMember(actor)) {
    return 'Only the design team or an admin can change the file link.';
  }
  // Starting the work needs someone to do it; swapping a link under review does not.
  if (task.assigneeId === null && OPEN.includes(task.status)) {
    return 'Assign this task to someone first.';
  }
  if (admin) return null;
  if (task.assigneeId !== actor.id && !isDesignLead(actor)) {
    return 'Only the assigned designer, a lead or an admin can change the file link.';
  }
  return LINK_OPEN.includes(task.status)
    ? null
    : 'The file link is locked once QC-2 has passed; an admin can change it.';
}

/**
 * Why `actor` can't remove a task's file link now, or null. A link added by mistake is taken
 * off by the assigned designer, a lead or an admin while the work is open. Once QC-1 has passed
 * the task is under review and needs a file: the link is replaced then, not removed.
 */
export function designFileRemoveProblem(actor: Actor, task: DesignTaskRef): string | null {
  if (!actor.active) return 'Your account is deactivated.';
  if (!isDesignLead(actor) && !has(actor, 'admin')) {
    if (!isDesignMember(actor)) return 'Only the design team or an admin can remove the file link.';
    if (task.assigneeId !== actor.id) {
      return 'Only the assigned designer, a lead or an admin can remove the file link.';
    }
  }
  return OPEN.includes(task.status)
    ? null
    : 'A task under review needs its file: replace the link instead.';
}

// ---------------------------------------------------------------- QC, client and upload

export const DESIGN_ACTIONS = [
  'qc1_pass',
  'qc1_fail',
  'qc2_pass',
  'qc2_fail',
  'client_approve',
  'client_changes',
  'client_comment',
  'mark_uploaded',
  'reopen',
  'client_as_is',
  'client_redesign',
  'discard',
  'restore',
] as const;
export type DesignAction = (typeof DESIGN_ACTIONS)[number];

export const DESIGN_ACTION_LABELS: Record<DesignAction, string> = {
  qc1_pass: 'QC-1 passed',
  qc1_fail: 'QC-1 failed',
  qc2_pass: 'QC-2 passed',
  qc2_fail: 'QC-2 failed',
  client_approve: 'Approve',
  client_changes: 'Request changes',
  client_comment: 'Add comment',
  mark_uploaded: 'Mark uploaded to HubSpot',
  reopen: 'Reopen',
  client_as_is: 'Use as it is',
  client_redesign: 'Redesign',
  discard: 'Discard',
  restore: 'Restore',
};

/** The statuses each action is taken from; a comment needs the task to be with the client. */
const FROM: Record<Exclude<DesignAction, 'client_comment'>, readonly DesignStatus[]> = {
  qc1_pass: ['AWAITING_QC1'],
  qc1_fail: ['AWAITING_QC1'],
  qc2_pass: ['AWAITING_QC2'],
  qc2_fail: ['AWAITING_QC2'],
  client_approve: ['AWAITING_CLIENT'],
  client_changes: ['AWAITING_CLIENT'],
  mark_uploaded: ['CLIENT_APPROVED'],
  reopen: ['AWAITING_QC2', 'AWAITING_CLIENT', 'CLIENT_APPROVED', 'UPLOADED'],
  // The client keeps a file unchanged while the work is still open (the same rule as the team's).
  client_as_is: ['NOT_STARTED', 'IN_PROGRESS', 'REWORK', 'AWAITING_QC1'],
  // The client asks for an old file to be redesigned after all: until they have approved it.
  client_redesign: [
    'NOT_STARTED',
    'IN_PROGRESS',
    'REWORK',
    'AWAITING_QC1',
    'AWAITING_QC2',
    'AWAITING_CLIENT',
  ],
  // Not once the client has approved it or it is on HubSpot: then it is finished.
  discard: [
    'NOT_STARTED',
    'IN_PROGRESS',
    'REWORK',
    'AWAITING_QC1',
    'AWAITING_QC2',
    'AWAITING_CLIENT',
  ],
  restore: ['DISCARDED'],
};

export interface DesignStepInput {
  /** The asset's copyright year is before the cut-off, so the client may use the file as it is. */
  oldAsset?: boolean;
  note?: string | null;
  /** Checklist items a failed QC sends back as rework. */
  failedItems?: readonly DesignItemCode[];
}

/** What an allowed action does; the service applies it and derives the new status. */
export interface DesignEffect {
  /** Starts a new revision round: the round's QC and client results are cleared. */
  newRound?: true;
  /** Checklist items set to Rework. */
  rework?: DesignItemCode[];
  qc1Passed?: true;
  qc2Passed?: true;
  clientApproved?: true;
  uploaded?: boolean;
  /** Entered by a lead for the client rather than by the client (C46's rule for pages). */
  onBehalf?: boolean;
  /** The client's discard (true) or a lead's restore (false). */
  discarded?: boolean;
  /** The current file is used unchanged (the client's choice, for an old asset). */
  asIs?: true;
  /**
   * The client wants the old file redesigned (0.23.0). When the task was using the current file
   * as it is, that is undone: the file link is cleared and every change is to be done again.
   */
  redesign?: { undoAsIs: boolean };
}

export type DesignStep = { ok: true; effect: DesignEffect } | { ok: false; reason: string };

const deny = (reason: string): DesignStep => ({ ok: false, reason });

/** Whether `actor` may take `action` on the task, and what it does. */
export function designStep(
  actor: Actor,
  task: DesignTaskRef,
  action: DesignAction,
  input: DesignStepInput = {},
): DesignStep {
  if (!actor.active) return deny('Your account is deactivated.');
  const lead = isDesignLead(actor);
  const client = isClientActor(actor);
  const mine = task.assigneeId !== null && task.assigneeId === actor.id;
  const isClientAction = action.startsWith('client_');
  // The client's own choices (0.22.0, 0.23.0): keep a file as it is, have it redesigned, or discard
  // it. Nobody else takes them.
  if (action === 'client_as_is' || action === 'client_redesign' || action === 'discard') {
    if (!client) return deny('Only the client can do this.');
  } else if (action === 'restore') {
    if (!lead && !has(actor, 'admin'))
      return deny('Only a design lead or an admin can restore a task.');
  } else if (isClientAction ? !client && !lead : !isDesignMember(actor)) {
    return deny(
      isClientAction
        ? "Only the client or a design lead can record the client's feedback."
        : 'Only the design team can work on design tasks.',
    );
  }
  if (action === 'client_as_is' && task.asIs) {
    return deny('This task already uses the current file as it is.');
  }
  if (action === 'client_as_is' && !input.oldAsset) {
    return deny('Only a file from before the cut-off year can be used as it is.');
  }
  if (action === 'client_redesign') {
    if (!input.oldAsset) {
      return deny(
        'The choice is for files from before the cut-off year; newer files are redesigned anyway.',
      );
    }
    if (task.clientChoice === 'REDESIGN' && !task.asIs) {
      return deny('This file is already marked for redesign.');
    }
  }
  if (action === 'client_comment') {
    if (!task.sentToClient) return deny('The client sees a task once it has passed QC-2.');
  } else if (!FROM[action].includes(task.status)) {
    return deny(
      `This task is ${DESIGN_STATUS_LABELS[task.status].toLowerCase()}, so "${DESIGN_ACTION_LABELS[action]}" isn't possible now.`,
    );
  }
  const failed = [...new Set(input.failedItems ?? [])];

  switch (action) {
    case 'qc1_pass':
    case 'qc1_fail':
      // QC-1 is the designer's own check (as for pages).
      if (!mine) return deny("QC-1 is recorded by the task's designer.");
      if (action === 'qc1_pass') return { ok: true, effect: { qc1Passed: true } };
      if (failed.length === 0) return deny('Tick the changes that need rework.');
      return { ok: true, effect: { newRound: true, rework: failed } };
    case 'qc2_pass':
    case 'qc2_fail':
      if (!lead) return deny('QC-2 is recorded by a design lead.');
      if (mine) return deny('You cannot QC-2 your own work.');
      if (action === 'qc2_pass') return { ok: true, effect: { qc2Passed: true } };
      if (failed.length === 0) return deny('Tick the changes that need rework.');
      if (!filled(input.note)) return deny('Say what needs to change.');
      return { ok: true, effect: { newRound: true, rework: failed } };
    case 'client_approve':
      return { ok: true, effect: { clientApproved: true, onBehalf: !client } };
    case 'client_changes':
      if (!filled(input.note)) return deny('Say what needs to change.');
      return { ok: true, effect: { newRound: true, onBehalf: !client } };
    case 'client_comment':
      if (!filled(input.note)) return deny('Write a comment first.');
      return { ok: true, effect: { onBehalf: !client } };
    case 'mark_uploaded':
      if (!mine && !lead) return deny('Only the assigned designer or a lead can do this.');
      return { ok: true, effect: { uploaded: true } };
    case 'reopen':
      if (!lead) return deny('Only a design lead can reopen a task.');
      if (!filled(input.note)) return deny('Say why it is being reopened.');
      return { ok: true, effect: { newRound: true, uploaded: false } };
    case 'client_as_is':
      return { ok: true, effect: { asIs: true } };
    case 'client_redesign':
      return { ok: true, effect: { redesign: { undoAsIs: task.asIs === true } } };
    case 'discard':
      return { ok: true, effect: { discarded: true } };
    case 'restore':
      return { ok: true, effect: { discarded: false } };
  }
}

/**
 * The client's words for a file, in the order they read on their dashboard (D1b, 0.22.0). The
 * team's stages stay internal: everything still open reads "With Markivis", or "Used as it is"
 * when the client chose to keep the current file.
 */
export const CLIENT_DESIGN_STATES = [
  'With Markivis',
  'Used as it is',
  'Being revised',
  'Waiting for your approval',
  'Approved',
  'Live on HubSpot',
  'Discarded',
] as const;
export type ClientDesignState = (typeof CLIENT_DESIGN_STATES)[number];

/**
 * `revised`: the file is in a later round (a QC or the client sent it back), which reads "Being
 * revised" even when its status is QC-1 again.
 */
export function clientDesignState(
  status: DesignStatus,
  asIs = false,
  revised = false,
): ClientDesignState {
  if (status === 'DISCARDED') return 'Discarded';
  if (status === 'AWAITING_CLIENT') return 'Waiting for your approval';
  if (status === 'CLIENT_APPROVED') return 'Approved';
  if (status === 'UPLOADED') return 'Live on HubSpot';
  if (status === 'REWORK' || revised) return 'Being revised';
  if (asIs) return 'Used as it is';
  return 'With Markivis';
}

/**
 * The client's words for one change of the checklist (0.23.0): what was changed in the file, with
 * nothing about who did it or how it was checked.
 */
export function clientChangeWords(status: DesignItemStatus): string {
  if (status === 'DONE') return 'Changed';
  if (status === 'NA') return 'No change needed';
  if (status === 'REWORK') return 'Being redone';
  return 'Not done yet';
}

/** Why a link can't be used as a task's file, or null. */
export function designFileUrlProblem(url: string): string | null {
  let parsed: URL;
  try {
    parsed = new URL(url.trim());
  } catch {
    return 'Paste the full link to the file, starting with https://.';
  }
  return parsed.protocol === 'https:' ? null : 'The file link must start with https://.';
}

// ---------------------------------------------------------------- progress

export interface SummaryTask {
  kind: DesignTaskKind;
  status: DesignStatus;
  assigneeId: number | null;
  due: IsoDate | null;
  resourceType: string | null;
  /** As in the sheet; several portfolios are separated by ";". */
  portfolio: string | null;
}

export interface GroupCount {
  name: string;
  total: number;
  done: number;
}

export interface PersonCount {
  assigneeId: number | null;
  total: number;
  /** Not started, in progress, rework or awaiting their QC-1. */
  open: number;
  /** Awaiting QC-2 or with the client. */
  inReview: number;
  done: number;
  overdue: number;
}

export interface DesignSummary {
  totals: {
    /** Files still wanted (discarded ones are in `discarded` only). */
    tasks: number;
    discarded: number;
    done: number;
    uploaded: number;
    /** Awaiting QC-1 or QC-2. */
    inQc: number;
    withClient: number;
    unassigned: number;
    overdue: number;
  };
  byStatus: Record<DesignStatus, number>;
  byKind: (GroupCount & { kind: DesignTaskKind })[];
  byPerson: PersonCount[];
  byType: GroupCount[];
  byPortfolio: GroupCount[];
}

export const NOT_SET = 'Not set';

/** A task is overdue when its due date has passed and the client hasn't approved it. */
export const isDesignOverdue = (t: { status: DesignStatus; due: IsoDate | null }, today: IsoDate) =>
  t.due !== null && t.due < today && !isDesignDone(t.status);

/** The first portfolio listed, for grouping. */
export const primaryPortfolio = (portfolio: string | null) =>
  (portfolio ?? '').split(';')[0]!.trim() || NOT_SET;

// ---------------------------------------------------------------- age filter and review table

/**
 * The Age filter of the design lists (I107): by the asset's copyright year against the cut-off,
 * or by how the file is handled. One definition for the Assets list, the client's review list
 * and the overview's review table, so a count always opens the same tasks.
 */
export const DESIGN_AGE_FILTERS = [
  'old',
  'new',
  'none',
  'third',
  'asis',
  'redesign',
  'undecided',
] as const;
export type DesignAgeFilter = (typeof DESIGN_AGE_FILTERS)[number];

export interface DesignAgeFacts {
  /** The asset's age by its copyright line; absent when it has not been worked out. */
  age?: { year: number | null; old: boolean } | null;
  /** The task uses the current file unchanged. */
  asIs?: boolean;
  /** The file is another publisher's document. */
  thirdParty?: boolean;
  /** The client's choice for an old file (0.23.0). */
  choice?: ClientChoice | null;
  /** The client can still choose for this file (it is old and not yet approved or discarded). */
  canChoose?: boolean;
}

/** Whether a task passes the Age filter; any other value (also "") lets everything through. */
export function designAgeMatch(filter: string, t: DesignAgeFacts): boolean {
  switch (filter) {
    case 'old':
      return t.age?.old === true;
    case 'new':
      return t.age != null && t.age.year !== null && !t.age.old;
    case 'none':
      return t.age == null || t.age.year === null;
    case 'third':
      return t.thirdParty === true;
    case 'asis':
      return t.asIs === true;
    case 'redesign':
      return t.choice === 'REDESIGN';
    // An old file nobody has decided about: not kept as it is, no choice from the client.
    case 'undecided':
      return t.age?.old === true && !t.asIs && !t.choice && t.canChoose !== false;
    default:
      return true;
  }
}

export interface PortfolioStatusRow {
  portfolio: string;
  counts: Record<DesignStatus, number>;
  total: number;
}

/**
 * The review table of the Design overview (I114): every portfolio down the side, every status
 * across, counting design tasks (files). Every portfolio that has a task gets a row, also when
 * `shown` leaves none of its tasks in, so the table keeps its shape while the filter changes.
 * An asset listed under several portfolios counts under the first; "Not set" comes last.
 */
export function designStatusByPortfolio<
  T extends { portfolio: string | null; status: DesignStatus },
>(
  tasks: readonly T[],
  shown: (task: T) => boolean = () => true,
): { rows: PortfolioStatusRow[]; totals: PortfolioStatusRow } {
  const blank = (portfolio: string): PortfolioStatusRow => ({
    portfolio,
    counts: Object.fromEntries(DESIGN_STATUSES.map((s) => [s, 0])) as Record<DesignStatus, number>,
    total: 0,
  });
  const rows = new Map<string, PortfolioStatusRow>();
  const totals = blank('All portfolios');
  for (const t of tasks) {
    const name = primaryPortfolio(t.portfolio);
    const key = name.toLowerCase().replace(/\s+/g, ' ');
    let row = rows.get(key);
    if (!row) rows.set(key, (row = blank(name)));
    if (!shown(t)) continue;
    row.counts[t.status] += 1;
    row.total += 1;
    totals.counts[t.status] += 1;
    totals.total += 1;
  }
  const last = (r: PortfolioStatusRow) => (r.portfolio === NOT_SET ? 1 : 0);
  return {
    rows: [...rows.values()].sort(
      (a, b) => last(a) - last(b) || a.portfolio.localeCompare(b.portfolio),
    ),
    totals,
  };
}

/** Groups by name ignoring case and spacing ("Analyst report" and "Analyst Report" are one). */
function groupBy(tasks: readonly SummaryTask[], name: (t: SummaryTask) => string): GroupCount[] {
  const groups = new Map<string, GroupCount>();
  for (const t of tasks) {
    const label = name(t);
    const key = label.toLowerCase().replace(/\s+/g, ' ');
    const g = groups.get(key) ?? { name: label, total: 0, done: 0 };
    g.total++;
    if (isDesignDone(t.status)) g.done++;
    groups.set(key, g);
  }
  return [...groups.values()].sort((a, b) => b.total - a.total || a.name.localeCompare(b.name));
}

export function designSummary(tasks: readonly SummaryTask[], today: IsoDate): DesignSummary {
  const byStatus = Object.fromEntries(DESIGN_STATUSES.map((s) => [s, 0])) as Record<
    DesignStatus,
    number
  >;
  for (const t of tasks) byStatus[t.status]++;
  // Discarded files are counted once, under their status; the work, the people and the groups
  // count the files still wanted.
  tasks = tasks.filter((t) => t.status !== 'DISCARDED');
  const people = new Map<number | null, PersonCount>();
  let overdue = 0;
  for (const t of tasks) {
    const late = isDesignOverdue(t, today);
    if (late) overdue++;
    const p = people.get(t.assigneeId) ?? {
      assigneeId: t.assigneeId,
      total: 0,
      open: 0,
      inReview: 0,
      done: 0,
      overdue: 0,
    };
    p.total++;
    if (isDesignDone(t.status)) p.done++;
    else if (t.status === 'AWAITING_QC2' || t.status === 'AWAITING_CLIENT') p.inReview++;
    else p.open++;
    if (late) p.overdue++;
    people.set(t.assigneeId, p);
  }
  return {
    totals: {
      tasks: tasks.length,
      discarded: byStatus.DISCARDED,
      done: byStatus.CLIENT_APPROVED + byStatus.UPLOADED,
      uploaded: byStatus.UPLOADED,
      inQc: byStatus.AWAITING_QC1 + byStatus.AWAITING_QC2,
      withClient: byStatus.AWAITING_CLIENT,
      unassigned: people.get(null)?.total ?? 0,
      overdue,
    },
    byStatus,
    byKind: DESIGN_TASK_KINDS.map((kind) => {
      const of = tasks.filter((t) => t.kind === kind);
      return {
        kind,
        name: DESIGN_TASK_LABELS[kind],
        total: of.length,
        done: of.filter((t) => isDesignDone(t.status)).length,
      };
    }),
    // Unassigned last, everyone else by how much they hold.
    byPerson: [...people.values()].sort(
      (a, b) => Number(a.assigneeId === null) - Number(b.assigneeId === null) || b.total - a.total,
    ),
    byType: groupBy(tasks, (t) => t.resourceType?.trim() || NOT_SET),
    byPortfolio: groupBy(tasks, (t) => primaryPortfolio(t.portfolio)),
  };
}
