// Where each of the client's comments stands (17 Nov 2026): the team marks a comment as being
// worked on (WIP) or resolved, and the client sees it. A comment nobody has marked is open.
export const COMMENT_STATUSES = ['OPEN', 'WIP', 'RESOLVED'] as const;
export type CommentStatus = (typeof COMMENT_STATUSES)[number];

export const COMMENT_STATUS_LABELS: Record<CommentStatus, string> = {
  OPEN: 'Open',
  WIP: 'WIP',
  RESOLVED: 'Resolved',
};

/** One client comment with its status; entries without text (a bare decision) are not comments. */
export interface ClientCommentRef {
  body: string | null;
  status: CommentStatus;
  /** Replies the team has written under it; left out counts as none. */
  replies?: number;
}

export interface ClientCommentSummary {
  /** The comment to show for the page: the latest one still open or in progress, else the latest. */
  text: string | null;
  status: CommentStatus | null;
  /** Comments not yet resolved (open or WIP). */
  unresolved: number;
  total: number;
  /** Comments not yet resolved that have no reply from the team. */
  unanswered: number;
  /** The comment shown has a reply from the team. */
  replied: boolean;
}

/** A page's comments, oldest first, as the Sheet shows them in one cell. */
export function summariseClientComments(
  entries: readonly ClientCommentRef[],
): ClientCommentSummary {
  const comments = entries.filter((e) => e.body !== null && e.body.trim() !== '');
  const pending = comments.filter((c) => c.status !== 'RESOLVED');
  const shown = pending.at(-1) ?? comments.at(-1) ?? null;
  return {
    text: shown?.body ?? null,
    status: shown?.status ?? null,
    unresolved: pending.length,
    total: comments.length,
    unanswered: pending.filter((c) => !c.replies).length,
    replied: (shown?.replies ?? 0) > 0,
  };
}

/** The longest shared note a page can carry. */
export const MAX_SHARED_NOTE = 1000;

/** The longest reply the team can write under a client's comment. */
export const MAX_COMMENT_REPLY = 2000;
/** Replies under one comment; beyond this the conversation belongs in a call. */
export const MAX_REPLIES_PER_COMMENT = 50;
