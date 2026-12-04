// Fixed vocabulary of the tracker: capabilities, phases, QC groups, change items and inputs.
// Source of truth: DATA_MODEL.md §1 and §3, and the updated Phase-1 sheet's journey (DECISIONS I66+).

/**
 * `client`: a Tata Communications reviewer (C38, S4). Held alone; see `capabilityProblem`.
 * `design_lead` and `design`: the separate design team's leads and executors (D1).
 */
export const CAPABILITIES = [
  'admin',
  'implement',
  'qc2',
  'release',
  'comment',
  'client',
  'design_lead',
  'design',
] as const;
export type Capability = (typeof CAPABILITIES)[number];

export const PHASES = ['P1A', 'P1B', 'P2'] as const;
export type Phase = (typeof PHASES)[number];

export const GATES = ['NONE', 'DESIGN', 'NPD', 'RELEASED', 'RELEASED_AND_NPD'] as const;
export type Gate = (typeof GATES)[number];

/**
 * Inputs a page needs from outside the team before some changes can be made (the updated Phase-1
 * sheet): NPD proposes the URL, metas and schema; the design agency shares imagery and icons.
 */
export const INPUT_KINDS = ['url', 'meta_title', 'meta_description', 'schema', 'imagery'] as const;
export type InputKind = (typeof INPUT_KINDS)[number];

export const INPUT_TYPES: Record<InputKind, { label: string; from: 'NPD' | 'Agency' }> = {
  url: { label: 'Proposed URL', from: 'NPD' },
  meta_title: { label: 'Meta title', from: 'NPD' },
  meta_description: { label: 'Meta description', from: 'NPD' },
  schema: { label: 'Schema', from: 'NPD' },
  imagery: { label: 'Imagery and icons (folder link)', from: 'Agency' },
};

export interface BundleType {
  code: 'B1' | 'BW' | 'B2' | 'B4';
  name: string;
  phase: Phase;
  /** Phase-1 groups decide release readiness; B4 is after go-live and needs no QC. */
  decidesRelease: boolean;
  /**
   * The QC each group goes through: QC-1 for nomenclature, an early QC-2 of the work in progress
   * (I111), one overall QC-2 for the page.
   */
  stages: readonly ('QC1' | 'QC2')[];
}

export const BUNDLE_TYPES: readonly BundleType[] = [
  { code: 'B1', name: 'Nomenclature', phase: 'P1A', decidesRelease: true, stages: ['QC1'] },
  { code: 'BW', name: 'WIP check', phase: 'P1A', decidesRelease: true, stages: ['QC2'] },
  { code: 'B2', name: 'Page changes', phase: 'P1A', decidesRelease: true, stages: ['QC2'] },
  { code: 'B4', name: 'After go-live', phase: 'P2', decidesRelease: false, stages: [] },
];
export type BundleCode = BundleType['code'];

/** The group whose QC-2 is the overall page QC: it covers every Phase-1 item. */
export const PAGE_QC_BUNDLE: BundleCode = 'B2';

/**
 * The early QC-2 of the work in progress (I111): it has no items of its own and checks every
 * Phase-1 change except the ones made last. Once it passes, the page can be sent to the client
 * as work in progress; the overall QC-2 follows when the later changes are done.
 */
export const WIP_QC_BUNDLE: BundleCode = 'BW';
/** The day the WIP check was introduced: nothing waited for it before then. */
export const WIP_CHECK_SINCE = '2026-11-23';
/** The changes made after the client has seen the work in progress. */
export const WIP_LATER_ITEMS: readonly string[] = ['MODULE', 'IMAGERY'];

export interface ChangeItemType {
  code: string;
  name: string;
  phase: Phase;
  bundle: BundleCode;
  gate: Gate;
  /** Inputs that must be on the page before the item can start (the "NPD" gate). */
  needs: readonly InputKind[];
  /** Null means "no estimate": the planner lists it as unestimated rather than counting 0. */
  defaultEstimateMin: number | null;
  sort: number;
}

const item = (t: Omit<ChangeItemType, 'needs'> & { needs?: InputKind[] }): ChangeItemType => ({
  needs: [],
  ...t,
});

/** In the order of the updated Phase-1 sheet's columns. */
export const CHANGE_ITEM_TYPES: readonly ChangeItemType[] = [
  item({
    code: 'NOM',
    name: 'Nomenclature',
    phase: 'P1A',
    bundle: 'B1',
    gate: 'NONE',
    defaultEstimateMin: null,
    sort: 10,
  }),
  item({
    code: 'CTA',
    name: 'CTA link above footer (Exp. Hub demo)',
    phase: 'P1A',
    bundle: 'B1',
    gate: 'NONE',
    defaultEstimateMin: null,
    sort: 15,
  }),
  item({
    code: 'LOGO',
    name: 'Sub-brand logo removal',
    phase: 'P1A',
    bundle: 'B1',
    gate: 'NONE',
    defaultEstimateMin: 15,
    sort: 20,
  }),
  item({
    code: 'META',
    name: 'Metas (title + description)',
    phase: 'P1A',
    bundle: 'B2',
    gate: 'NPD',
    needs: ['meta_title', 'meta_description'],
    defaultEstimateMin: 10,
    sort: 30,
  }),
  item({
    code: 'URL',
    name: 'URL change (final)',
    phase: 'P1A',
    bundle: 'B2',
    gate: 'NPD',
    needs: ['url'],
    defaultEstimateMin: null,
    sort: 35,
  }),
  item({
    code: 'SCHEMA',
    name: 'Schema',
    phase: 'P1A',
    bundle: 'B2',
    gate: 'NPD',
    needs: ['schema'],
    defaultEstimateMin: 5,
    sort: 40,
  }),
  item({
    code: 'ANCHOR',
    name: 'Anchor text / links',
    phase: 'P1A',
    bundle: 'B2',
    gate: 'NONE',
    defaultEstimateMin: null,
    sort: 50,
  }),
  item({
    code: 'MODULE',
    name: 'Module changes',
    phase: 'P1B',
    bundle: 'B2',
    gate: 'DESIGN',
    defaultEstimateMin: null,
    sort: 60,
  }),
  item({
    code: 'IMAGERY',
    name: 'Imagery / icons',
    phase: 'P1B',
    bundle: 'B2',
    gate: 'NPD',
    needs: ['imagery'],
    defaultEstimateMin: null,
    sort: 70,
  }),
  item({
    code: 'BREADCRUMB',
    name: 'Breadcrumb',
    phase: 'P2',
    bundle: 'B4',
    gate: 'NONE',
    defaultEstimateMin: null,
    sort: 90,
  }),
];

export function itemsInBundle(bundle: BundleCode): ChangeItemType[] {
  return CHANGE_ITEM_TYPES.filter((t) => t.bundle === bundle);
}
