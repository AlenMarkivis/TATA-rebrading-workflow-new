// Status vocabularies (DATA_MODEL.md §1). The database enums are built from these lists,
// so the order of each array is part of the schema: append new values, never reorder.

export const ITEM_STATUSES = ['NOT_STARTED', 'IN_PROGRESS', 'DONE', 'NA', 'REWORK'] as const;
export type ItemStatus = (typeof ITEM_STATUSES)[number];

export const BUNDLE_STATES = [
  'NOT_READY',
  'AWAITING_QC1',
  'AWAITING_QC2',
  'PASSED',
  'REWORK',
  'NA',
] as const;
export type BundleState = (typeof BUNDLE_STATES)[number];

/** Exclusive page statuses in precedence order (PRD §6.3): the first matching rule wins. */
export const PAGE_STATUSES = [
  'OUT_OF_SCOPE',
  'POST_RELEASE_VERIFIED',
  'RELEASED',
  'APPROVED',
  'AWAITING_APPROVAL',
  'REWORK',
  'AWAITING_QC2',
  'AWAITING_QC1',
  'IN_PROGRESS',
  'NOT_STARTED',
] as const;
export type PageStatus = (typeof PAGE_STATUSES)[number];

/** Overlay flags shown on top of the exclusive status and counted separately (PRD §6.3). */
export const PAGE_FLAGS = [
  'BLOCKED',
  'OVERDUE',
  'DUE_SOON',
  'GATED_DESIGN',
  'GATED_NPD',
  'VERIFY',
  'NO_STAGING',
] as const;
export type PageFlag = (typeof PAGE_FLAGS)[number];

export const QC_STAGES = ['QC1', 'QC2'] as const;
export type QcStage = (typeof QC_STAGES)[number];

export const QC_RESULTS = ['PASS', 'FAIL'] as const;
export type QcResult = (typeof QC_RESULTS)[number];

export const PAGE_STATUS_LABELS: Record<PageStatus, string> = {
  OUT_OF_SCOPE: 'Out of scope',
  POST_RELEASE_VERIFIED: 'Post-release verified',
  RELEASED: 'Released',
  APPROVED: 'Approved for release',
  AWAITING_APPROVAL: 'Awaiting approval',
  REWORK: 'Rework required',
  AWAITING_QC2: 'Awaiting QC-2',
  AWAITING_QC1: 'Awaiting QC-1',
  IN_PROGRESS: 'In progress',
  NOT_STARTED: 'Not started',
};
