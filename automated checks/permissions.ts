// Capability checks and separation of duties (PRD §2.2–§2.3, C10, C12, C15, C25, C35).
// Every API command calls `authorize` once before acting; the UI only mirrors the result.
import type { Capability } from './catalogue';

export interface Actor {
  id: number;
  active: boolean;
  capabilities: readonly Capability[];
}

export interface PageRef {
  assigneeId: number | null;
}

export type Command =
  /** Settings, users, holidays, imports, exports, planner approval, reassignment. */
  | { kind: 'admin' }
  /** Update items, mark N/A, log time, submit a bundle for QC-1 on a page. */
  | { kind: 'page:work'; page: PageRef }
  | { kind: 'staging:update'; page: PageRef }
  | { kind: 'qc1:record'; page: PageRef }
  /**
   * `implementerIds`: everyone who implemented an item in the bundle. `ownWorkAllowed`: this
   * person is named in the setting that lets them record the WIP QC-2 on a page they worked on
   * (I113); it never applies to the overall QC-2.
   */
  | { kind: 'qc2:record'; implementerIds: readonly number[]; ownWorkAllowed?: boolean }
  /** `implementerIds`: everyone who implemented any Phase-1 item on the page. */
  | { kind: 'release:approve'; implementerIds: readonly number[] }
  /** Revoke an approval before release (PRD §6.4). */
  | { kind: 'release:revoke' }
  | { kind: 'release:event' }
  /** Read a page's staging metas and compare them with NPD's (S5). */
  | { kind: 'staging:check' }
  /** Record the client's comment or decision on their behalf (C38, until clients sign in). */
  | { kind: 'client:record' }
  | { kind: 'qc:correct' }
  | { kind: 'release:correct' }
  | { kind: 'blocker:raise' }
  /** Edit or resolve a blocker: whoever raised it, its owner, the page's assignee, or an admin. */
  | { kind: 'blocker:manage'; raisedBy: number; ownerId: number | null; page: PageRef }
  | { kind: 'comment:add' }
  /**
   * What the team tells the client on a page: the shared note, and where each of the client's
   * comments stands (open, WIP, resolved). Anyone on the team; never the client.
   */
  | { kind: 'shared:write' }
  /** Send a page to the client as work in progress, or close that round (I111). */
  | { kind: 'wip:send' }
  | { kind: 'previewToken:view' }
  | { kind: 'activity:correct'; authorId: number };

export type CommandKind = Command['kind'];

export type Decision = { ok: true } | { ok: false; reason: string };

const allow: Decision = { ok: true };
const deny = (reason: string): Decision => ({ ok: false, reason });

export function has(actor: Actor, capability: Capability): boolean {
  return actor.active && actor.capabilities.includes(capability);
}

const isAssignee = (actor: Actor, page: PageRef) =>
  page.assigneeId !== null && page.assigneeId === actor.id;

export function authorize(actor: Actor, command: Command): Decision {
  if (!actor.active) return deny('Your account is deactivated.');

  switch (command.kind) {
    case 'admin':
    case 'qc:correct':
    case 'release:correct':
      return has(actor, 'admin') ? allow : deny('Only an admin can do this.');

    case 'page:work':
    case 'staging:update':
      if (has(actor, 'admin')) return allow;
      if (has(actor, 'implement') && isAssignee(actor, command.page)) return allow;
      return deny("Only the page's assignee or an admin can update this page.");

    case 'qc1:record':
      // QC-1 is the implementer's own check; admins correct it rather than record it.
      if (has(actor, 'implement') && isAssignee(actor, command.page)) return allow;
      return deny("QC-1 is recorded by the page's assignee.");

    case 'qc2:record':
      if (!has(actor, 'qc2')) return deny('You are not a QC-2 reviewer.');
      if (command.implementerIds.includes(actor.id) && !command.ownWorkAllowed) {
        return deny('You cannot QC-2 a bundle containing your own work.');
      }
      return allow;

    case 'release:approve':
      if (!has(actor, 'release')) return deny('You are not a release approver.');
      if (command.implementerIds.includes(actor.id)) {
        return deny('You cannot approve a page containing your own work.');
      }
      return allow;

    case 'release:event':
      return has(actor, 'release') || has(actor, 'admin')
        ? allow
        : deny('Only a release approver or an admin can record a release.');

    case 'staging:check':
      return has(actor, 'implement') || has(actor, 'qc2') || has(actor, 'admin')
        ? allow
        : deny('Only someone who works on or checks pages can run the staging check.');

    case 'client:record':
      // The client records their own; Markivis may record it on their behalf (C38, S4).
      return has(actor, 'client') || has(actor, 'release') || has(actor, 'admin')
        ? allow
        : deny("Only the client, a release approver or an admin can record the client's feedback.");

    case 'release:revoke':
      return has(actor, 'release') || has(actor, 'admin')
        ? allow
        : deny('Only a release approver or an admin can revoke an approval.');

    case 'blocker:raise':
      return allow;

    case 'blocker:manage':
      return has(actor, 'admin') ||
        command.raisedBy === actor.id ||
        command.ownerId === actor.id ||
        isAssignee(actor, command.page)
        ? allow
        : deny(
            'Only whoever raised the blocker, its owner, the page assignee or an admin can change it.',
          );

    case 'comment:add':
      return has(actor, 'comment') ? allow : deny('You cannot comment.');

    case 'shared:write':
      return !has(actor, 'client') &&
        (['admin', 'implement', 'qc2', 'release', 'comment'] as const).some((c) => has(actor, c))
        ? allow
        : deny('Only the Markivis team writes notes for the client.');

    case 'wip:send':
      return !has(actor, 'client') &&
        (['admin', 'implement', 'qc2', 'release'] as const).some((c) => has(actor, c))
        ? allow
        : deny('Only someone who works on, checks or approves pages sends them to the client.');

    case 'previewToken:view':
      // Clients review pages on their preview links (S4).
      return has(actor, 'implement') || has(actor, 'admin') || has(actor, 'client')
        ? allow
        : deny('Preview tokens are hidden for view-only users.');

    case 'activity:correct':
      return command.authorId === actor.id || has(actor, 'admin')
        ? allow
        : deny('You can only correct your own updates.');
  }
}

/** A client reviewer: sees only the Sheet and page reviews (S4). */
export const isClient = (actor: Actor) => has(actor, 'client');

/**
 * Why a set of capabilities can't be given, or null: a client account holds nothing else, and a
 * design team member is either a lead or an executor (D1).
 */
export function capabilityProblem(capabilities: readonly Capability[]): string | null {
  if (capabilities.includes('client') && capabilities.length > 1) {
    return 'A client account has only the Client capability.';
  }
  if (capabilities.includes('design') && capabilities.includes('design_lead')) {
    return 'A design team member is either a lead or an executor, not both.';
  }
  return null;
}

export function can(actor: Actor, command: Command): boolean {
  return authorize(actor, command).ok;
}
