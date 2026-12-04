// The fields a general import can set (PRD FR-H.1, FR-H.10, docs/IMPORT_FORMAT.md): one canonical
// column header per field, aliases for suggesting a mapping from someone else's headers, and the
// mapping rules. Built-in templates "Tracker update", "Staging URLs" and "NPD and agency inputs"
// are these fields under their canonical headers; a custom import maps any file's columns onto them.
import { CHANGE_ITEM_TYPES, PHASES, type Phase } from './catalogue';
import type { ItemStatus } from './statuses';

export type ImportFieldKind =
  | 'pageId'
  | 'liveUrl'
  | 'text'
  | 'stagingUrl'
  | 'previewUrl'
  | 'input'
  | 'inputLink'
  | 'metaPair'
  | 'assignee'
  | 'itemStatus'
  | 'minutes'
  | 'date'
  | 'note';

export interface ImportField {
  /** The key the import pipeline uses (importers/fields.ts), or `page_id` / `live_url` / `assignee`. */
  key: string;
  /** The canonical column header (docs/IMPORT_FORMAT.md). */
  header: string;
  kind: ImportFieldKind;
  /** What the column holds, for the format document and the mapping screen. */
  help: string;
  aliases: RegExp[];
}

/** Short item names used in column headers ("Metas status", "Metas estimate (min)"). */
export const ITEM_HEADER_NAMES: Record<string, string> = {
  NOM: 'Nomenclature',
  CTA: 'CTA link',
  LOGO: 'Logo removal',
  META: 'Metas',
  SCHEMA: 'Schema',
  ANCHOR: 'Anchor text',
  MODULE: 'Module check',
  IMAGERY: 'Imagery',
  URL: 'URL change',
  BREADCRUMB: 'Breadcrumb',
};
const ITEM_WORDS: Record<string, string> = {
  NOM: 'nomenclature',
  CTA: 'cta link update|cta link|cta',
  LOGO: 'logo removal|logo',
  META: 'metas?',
  SCHEMA: 'schema',
  ANCHOR: 'anchor text|anchor',
  MODULE: 'module check|module theme|module',
  IMAGERY: 'imagery|imagery/icons|icons',
  URL: 'url change - final|url change|url changes|slug',
  BREADCRUMB: 'breadcrumbs?',
};

const phaseHeader = (p: Phase) => `Phase ${p.slice(1)}`;

export const IMPORT_FIELDS: readonly ImportField[] = [
  {
    key: 'page_id',
    header: 'Page ID',
    kind: 'pageId',
    help: 'The tracker’s ID, e.g. TC-0042. Either this or the live URL identifies the page.',
    aliases: [/^(page )?id$/, /^tc id$/],
  },
  {
    key: 'live_url',
    header: 'Live URL',
    kind: 'liveUrl',
    help: 'The page on www.tatacommunications.com. Matched after normalising (case, slashes, tracking).',
    aliases: [/live url/, /^url$/, /^page url$/, /^link$/],
  },
  {
    key: 'page_name',
    header: 'Page name',
    kind: 'text',
    help: 'Needed (with Type of page and Live URL) to add a page.',
    aliases: [/^page name/, /^name$/, /^(page )?title$/],
  },
  {
    key: 'page_type',
    header: 'Type of page',
    kind: 'text',
    help: 'For example Product, Solution, Blog.',
    aliases: [/^type( of page)?$/, /^page type$/],
  },
  {
    key: 'portfolio',
    header: 'Portfolio',
    kind: 'text',
    help: 'For example Cloud, Network.',
    aliases: [/^portfolio/],
  },
  {
    key: 'staging_url',
    header: 'Staging URL',
    kind: 'stagingUrl',
    help: 'The HubSpot staging clone; its host must be on the staging allowlist.',
    aliases: [/^staging/],
  },
  {
    key: 'preview_url',
    header: 'Preview URL',
    kind: 'previewUrl',
    help: 'The preview link after changes; same host rule as the staging URL.',
    aliases: [/^preview (url|link)/],
  },
  // Inputs from NPD and the agency (I67, I76). Blank cells never clear an input.
  {
    key: 'input.url',
    header: 'Proposed URL',
    kind: 'input',
    help: 'The URL (or path) NPD proposes for the page.',
    aliases: [/^url proposed/, /^proposed (url|slug)/, /^new (url|slug)/],
  },
  {
    key: 'input.meta_title',
    header: 'Meta title',
    kind: 'input',
    help: 'The meta title NPD proposes.',
    aliases: [/^meta ?title/, /^(seo )?title tag/],
  },
  {
    key: 'input.meta_description',
    header: 'Meta description',
    kind: 'input',
    help: 'The meta description NPD proposes.',
    aliases: [/^meta ?desc/],
  },
  {
    key: 'metas',
    header: 'Metas proposed',
    kind: 'metaPair',
    help: 'Title and description in one cell, as "Meta: … Descp: …" (or "Title: … Description: …", or two lines). Sets Meta title and Meta description.',
    aliases: [/^metas? proposed/, /^meta title (and|&|\+) desc/],
  },
  {
    key: 'input.schema',
    header: 'Schema markup',
    kind: 'input',
    help: 'The schema NPD proposes (JSON-LD or notes).',
    aliases: [/^schemas? proposed/, /^schema (markup|code|json)/, /^json-?ld/],
  },
  {
    key: 'input.imagery',
    header: 'Imagery folder link',
    kind: 'inputLink',
    help: 'A link (http or https) to the folder of imagery and icons the agency shared.',
    aliases: [
      /^(imagery|images|icons|assets)( (and|&) icons)? (folder|link|url)/,
      /^agency (folder|link)/,
    ],
  },
  {
    key: 'assignee',
    header: 'Assigned to',
    kind: 'assignee',
    help: 'A team member’s name. Used only when the import adds the page; imports never reassign.',
    aliases: [/^assign(ed)?( to)?$/, /^owner$/],
  },
  ...CHANGE_ITEM_TYPES.flatMap((t): ImportField[] => [
    {
      key: `item.${t.code}.status`,
      header: `${ITEM_HEADER_NAMES[t.code]} status`,
      kind: 'itemStatus',
      help: 'Not started, In progress, Done or N/A. Rework is set by QC only.',
      aliases: [new RegExp(`^(${ITEM_WORDS[t.code]})( changes| status)?$`)],
    },
    {
      key: `item.${t.code}.estimate`,
      header: `${ITEM_HEADER_NAMES[t.code]} estimate (min)`,
      kind: 'minutes',
      help: 'Whole minutes, 0 or more.',
      aliases: [new RegExp(`^(${ITEM_WORDS[t.code]}) (estimate|effort|mins?|minutes)`)],
    },
  ]),
  ...PHASES.flatMap((p): ImportField[] => [
    {
      key: `phase.${p}.planned_start`,
      header: `${phaseHeader(p)} planned start`,
      kind: 'date',
      help: 'A date: 2026-11-03 or 3-Nov-2026.',
      aliases: [new RegExp(`^phase ${p.slice(1).toLowerCase()} (planned )?start`)],
    },
    {
      key: `phase.${p}.due_date`,
      header: `${phaseHeader(p)} due date`,
      kind: 'date',
      help: 'A date: 2026-11-03 or 3-Nov-2026.',
      aliases: [new RegExp(`^phase ${p.slice(1).toLowerCase()} due`)],
    },
  ]),
  {
    key: 'note.update',
    header: 'Note',
    kind: 'note',
    help: 'Added to the page’s activity as a note (once per different text).',
    aliases: [/^notes?$/, /^comments?$/, /^remarks?$/],
  },
];

export const IMPORT_FIELD_BY_KEY: ReadonlyMap<string, ImportField> = new Map(
  IMPORT_FIELDS.map((f) => [f.key, f]),
);

/** Header text as compared and stored in mappings: trimmed, lower case, single spaces. */
export const tidyHeader = (h: string) =>
  h
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/[:*]+$/, '');

/**
 * Suggests a field for each column header: the canonical header first, then aliases. Each field
 * is suggested at most once (the first matching column). `allowed` limits the fields considered.
 */
export function suggestMapping(
  headers: readonly (string | null)[],
  allowed?: ReadonlySet<string>,
): (string | null)[] {
  const fields = IMPORT_FIELDS.filter((f) => !allowed || allowed.has(f.key));
  const used = new Set<string>();
  const out: (string | null)[] = headers.map(() => null);
  const pass = (test: (f: ImportField, h: string) => boolean) => {
    headers.forEach((raw, i) => {
      if (out[i] || !raw) return;
      const h = tidyHeader(raw);
      const f = fields.find((x) => !used.has(x.key) && test(x, h));
      if (f) {
        out[i] = f.key;
        used.add(f.key);
      }
    });
  };
  pass((f, h) => tidyHeader(f.header) === h);
  pass((f, h) => f.aliases.some((a) => a.test(h)));
  return out;
}

/** Why a column mapping can't be used, or null. `fields` holds one field key per mapped column. */
export function mappingProblem(fields: readonly string[]): string | null {
  const unknown = fields.find((f) => !IMPORT_FIELD_BY_KEY.has(f));
  if (unknown) return `Unknown field ${unknown}.`;
  const twice = fields.find((f, i) => fields.indexOf(f) !== i);
  if (twice) return `${IMPORT_FIELD_BY_KEY.get(twice)!.header} is mapped to two columns.`;
  if (!fields.includes('page_id') && !fields.includes('live_url')) {
    return 'Map a column to Page ID or Live URL, so rows can be matched to pages.';
  }
  if (fields.every((f) => f === 'page_id' || f === 'live_url')) {
    return 'Map at least one column with values to import.';
  }
  return null;
}

const STATUS_WORDS: Record<string, ItemStatus> = {
  'not started': 'NOT_STARTED',
  'to do': 'NOT_STARTED',
  'in progress': 'IN_PROGRESS',
  wip: 'IN_PROGRESS',
  done: 'DONE',
  complete: 'DONE',
  completed: 'DONE',
  na: 'NA',
  'n/a': 'NA',
  'not applicable': 'NA',
};

/** An item status from its words; Rework is refused (only QC sets it). */
export function parseItemStatus(
  value: string,
): { ok: true; status: ItemStatus } | { ok: false; reason: string } {
  const word = value.trim().toLowerCase().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ');
  if (word === 'rework') return { ok: false, reason: 'Rework is set by QC, not by an import.' };
  const status = STATUS_WORDS[word];
  return status
    ? { ok: true, status }
    : {
        ok: false,
        reason: `"${value.trim()}" is not a status (Not started, In progress, Done, N/A).`,
      };
}

/**
 * Splits one "metas" cell into title and description (NPD's sheet writes "Meta: … Descp: …").
 * Also reads "Title: … Description: …", and two lines without labels (title first). Null when the
 * two can't be told apart.
 */
export function splitMetas(
  value: string,
): { title: string | null; description: string | null } | null {
  const text = value.replace(/\r\n?/g, '\n').trim();
  if (!text) return null;
  const labelled = text.match(
    /^(?:meta\s*title|meta|title)\s*[:\-–]\s*([\s\S]*?)\s*(?:(?:meta\s*)?desc(?:ription|p)?\.?\s*[:\-–]\s*([\s\S]*))?$/i,
  );
  if (labelled) {
    const title = labelled[1]!.trim() || null;
    const description = labelled[2]?.trim() || null;
    return title || description ? { title, description } : null;
  }
  const descOnly = text.match(/^(?:meta\s*)?desc(?:ription|p)?\.?\s*[:\-–]\s*([\s\S]+)$/i);
  if (descOnly) return { title: null, description: descOnly[1]!.trim() };
  const lines = text
    .split('\n')
    .map((l) => l.trim())
    .filter(Boolean);
  if (lines.length === 2) return { title: lines[0]!, description: lines[1]! };
  return null;
}
