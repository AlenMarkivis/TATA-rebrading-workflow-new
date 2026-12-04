// Field-level import diff and the conflict rule (PRD §11, FR-H.2–H.4, C28, DATA_MODEL.md §5).
// Pure: the API loads the current values and the last imported values, and stores the result as
// the import preview. Applying the same file twice must produce no changes the second time.

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

export const IMPORT_ACTIONS = [
  'ADDED',
  'UPDATED',
  'UNCHANGED',
  'SKIPPED',
  'CONFLICT',
  'ERROR',
  /** Baseline refresh only: an in-scope page the file doesn't list (FR-H.5). Never deleted. */
  'NOT_IN_FILE',
] as const;
export type ImportAction = (typeof IMPORT_ACTIONS)[number];

/**
 * - `UNCHANGED`: the app already holds the file's value.
 * - `KEPT`: the file repeats the value it gave last time, and the app value was changed since —
 *   that earlier decision stands (C28: never silently overwrite).
 * - `UPDATE`: nobody changed the field in the app since it was last imported, so the file wins.
 * - `CONFLICT`: changed in the app since the last import and the file disagrees — a person decides.
 */
export type FieldOutcome = 'UNCHANGED' | 'KEPT' | 'UPDATE' | 'CONFLICT';

export interface FieldState {
  current: Json;
  /** The value the last import of this field wrote or proposed; absent if never imported. */
  lastImport?: { value: Json };
  /**
   * For a field never imported: whether it still holds its system default (nobody edited it).
   * Ignored when `lastImport` is present.
   */
  pristine: boolean;
}

export interface FieldDiff {
  field: string;
  current: Json;
  incoming: Json;
  outcome: FieldOutcome;
}

/** Stable JSON text: object keys sorted, so `{a, b}` and `{b, a}` compare equal. */
export function canonical(value: Json): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  const keys = Object.keys(value).sort();
  return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical(value[k]!)}`).join(',')}}`;
}

export const sameValue = (a: Json, b: Json) => canonical(a) === canonical(b);

export function diffField(incoming: Json, state: FieldState): FieldOutcome {
  if (sameValue(incoming, state.current)) return 'UNCHANGED';
  if (state.lastImport) {
    if (sameValue(incoming, state.lastImport.value)) return 'KEPT';
    return sameValue(state.current, state.lastImport.value) ? 'UPDATE' : 'CONFLICT';
  }
  return state.pristine ? 'UPDATE' : 'CONFLICT';
}

/** Diffs every incoming field of a row that matched an existing page. */
export function diffImportFields(
  incoming: Readonly<Record<string, Json>>,
  stateOf: (field: string) => FieldState,
): FieldDiff[] {
  return Object.entries(incoming).map(([field, value]) => {
    const state = stateOf(field);
    return { field, current: state.current, incoming: value, outcome: diffField(value, state) };
  });
}

/** Row action for a matched page: any conflict wins, then any update, else unchanged. */
export function matchedRowAction(diffs: readonly FieldDiff[]): ImportAction {
  if (diffs.some((d) => d.outcome === 'CONFLICT')) return 'CONFLICT';
  if (diffs.some((d) => d.outcome === 'UPDATE')) return 'UPDATED';
  return 'UNCHANGED';
}

export type ConflictChoice = 'KEEP_APP' | 'TAKE_FILE';

/** The fields to write for a matched row, after applying the conflict choice for that row. */
export function fieldsToWrite(diffs: readonly FieldDiff[], choice: ConflictChoice): FieldDiff[] {
  return diffs.filter(
    (d) => d.outcome === 'UPDATE' || (d.outcome === 'CONFLICT' && choice === 'TAKE_FILE'),
  );
}

export function countActions(actions: readonly ImportAction[]): Record<ImportAction, number> {
  const counts = Object.fromEntries(IMPORT_ACTIONS.map((a) => [a, 0])) as Record<
    ImportAction,
    number
  >;
  for (const a of actions) counts[a] += 1;
  return counts;
}

/** Rows that change data: typed confirmation is needed above the threshold (PRD §11 step 8). */
export const CONFIRM_ABOVE_CHANGES = 50;
export const CONFIRM_WORD = 'APPLY';

export type ImportMode = 'INCREMENTAL' | 'BASELINE';

/** A baseline refresh always needs the typed word; otherwise only above the threshold (FR-H.5). */
export function needsConfirmation(
  counts: Record<ImportAction, number>,
  mode: ImportMode = 'INCREMENTAL',
): boolean {
  return (
    mode === 'BASELINE' || counts.ADDED + counts.UPDATED + counts.CONFLICT > CONFIRM_ABOVE_CHANGES
  );
}
