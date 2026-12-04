// "Send WIP to client" (I111): once a page has passed its WIP QC-2 (every change except module
// changes and imagery), the team can send it to the client as work in progress. The client looks
// at the staging page and asks for changes in the comments, or says there are none; the team then
// makes the module and imagery changes and the page goes on to its overall QC-2 and the client's
// final review. Pure: the API keeps the events (append-only) and derives the state from them.
import type { BundleState } from './statuses';

/**
 * SENT: the team sends the page. CLIENT_OK: the client has no changes. CLOSED: the team ends the
 * round. SENT_BACK: a QC-2 reviewer sent changes back to the team while the page was with the
 * client (recorded with that QC result), so the page is being changed.
 */
export const WIP_EVENT_KINDS = ['SENT', 'CLIENT_OK', 'CLOSED', 'SENT_BACK'] as const;
export type WipEventKind = (typeof WIP_EVENT_KINDS)[number];

/** Where the client's look at the work in progress stands. */
export const WIP_STATES = [
  'NONE',
  'WITH_CLIENT',
  'CHANGES',
  'CHANGING',
  'CLIENT_OK',
  'CLOSED',
] as const;
export type WipState = (typeof WIP_STATES)[number];

/** In the team's words. */
export const WIP_STATE_LABELS: Record<WipState, string> = {
  NONE: 'Not sent',
  WITH_CLIENT: 'With client',
  CHANGES: 'Changes asked',
  CHANGING: 'Being changed',
  CLIENT_OK: 'No changes',
  CLOSED: 'Closed',
};
/** In the client's words. */
export const WIP_CLIENT_LABELS: Record<WipState, string> = {
  NONE: 'Not sent yet',
  WITH_CLIENT: 'Waiting for you',
  CHANGES: 'You asked for changes',
  CHANGING: 'Changes being made',
  CLIENT_OK: 'No changes',
  CLOSED: 'Closed',
};

export const MAX_WIP_NOTE = 1000;

export interface WipEvent {
  kind: WipEventKind;
  at: Date;
  note?: string | null;
}
/** One of the client's comments on the page: when it was written and whether it is resolved. */
export interface WipComment {
  at: Date;
  resolved: boolean;
}

export interface WipStanding {
  state: WipState;
  /** When the page was last sent, and what the team asked the client to look at. */
  sentAt: Date | null;
  note: string | null;
  /** How many times it has been sent. */
  rounds: number;
  /** The client's comments since it was last sent that are not resolved yet. */
  openComments: number;
}

/**
 * The state from the page's WIP events (oldest first) and the client's comments. While the page
 * is with the client, a comment of theirs that is not resolved yet reads as "changes asked".
 */
export function wipStanding(
  events: readonly WipEvent[],
  comments: readonly WipComment[] = [],
): WipStanding {
  const sent = events.filter((e) => e.kind === 'SENT');
  const last = events.at(-1);
  const lastSent = sent.at(-1) ?? null;
  if (!last || !lastSent) {
    return { state: 'NONE', sentAt: null, note: null, rounds: 0, openComments: 0 };
  }
  const openComments = comments.filter(
    (c) => !c.resolved && c.at.getTime() >= lastSent.at.getTime(),
  ).length;
  const state: WipState =
    last.kind === 'CLIENT_OK'
      ? 'CLIENT_OK'
      : last.kind === 'CLOSED'
        ? 'CLOSED'
        : last.kind === 'SENT_BACK'
          ? 'CHANGING'
          : openComments > 0
            ? 'CHANGES'
            : 'WITH_CLIENT';
  return {
    state,
    sentAt: lastSent.at,
    note: lastSent.note?.trim() || null,
    rounds: sent.length,
    openComments,
  };
}

/** The page is with the client as work in progress (answered or not). */
export const wipOpen = (state: WipState) => state === 'WITH_CLIENT' || state === 'CHANGES';

export interface WipPage {
  inScope: boolean;
  approved: boolean;
  released: boolean;
  /** The state of the WIP check (`bundleState('BW', …)`). */
  wipCheck: BundleState;
  /** The state of the overall QC-2 (`bundleState('B2', …)`). */
  pageQc: BundleState;
  /** The page has a staging or preview link for the client to open. */
  hasLink: boolean;
}

/** Why the page can't be sent to the client as work in progress now, or null. */
export function wipSendProblem(page: WipPage, state: WipState): string | null {
  if (!page.inScope) return 'This page is out of scope.';
  if (page.released) return 'The page is released.';
  if (page.approved) {
    return 'The page is approved for release: the client reviews it there, for the final time.';
  }
  if (page.wipCheck === 'NA') {
    return 'This page has no module or imagery work left to do, so it goes to its overall QC-2 and the client’s final review.';
  }
  if (page.pageQc === 'AWAITING_QC2' || page.pageQc === 'PASSED') {
    return 'Module changes and imagery are done: the page is past its work in progress and goes to the client for the final review.';
  }
  if (page.wipCheck === 'REWORK') {
    return 'Changes were sent back. Send the page again once they are made and the WIP QC-2 has passed.';
  }
  if (page.wipCheck !== 'PASSED') return 'Send the page once it has passed its WIP QC-2.';
  if (!page.hasLink) return 'Add a staging URL first, so the client has a page to open.';
  if (state === 'WITH_CLIENT') return 'The page is already with the client.';
  return null;
}

/** Why the client can't say "no changes" now, or null. */
export function wipAnswerProblem(state: WipState): string | null {
  if (state === 'NONE') return 'This page has not been sent as work in progress.';
  if (state === 'CLIENT_OK') return 'This is already recorded as “no changes”.';
  if (state === 'CHANGING') {
    return 'Markivis is making changes to this page and will send it again.';
  }
  if (state === 'CLOSED') {
    return 'Markivis has closed this round. Write a comment if something should change.';
  }
  return null;
}

/** Why the team can't close the round now, or null. */
export function wipCloseProblem(state: WipState): string | null {
  return wipOpen(state) ? null : 'The page is not with the client as work in progress.';
}
