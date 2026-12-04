// Blocker register (PRD FR-J.1, C15, C32, C33). Anyone can raise a blocker on any page; it is
// resolved with a note. Blocked pages keep their due dates and show the Blocked flag.

export const BLOCKER_TYPES = [
  'AWAITING_NPD',
  'MISSING_STAGING',
  'NAMING_DECISION',
  'DESIGN_ASSETS',
  'HUBSPOT_TECH',
] as const;
export type BlockerType = (typeof BLOCKER_TYPES)[number];

export const BLOCKER_TYPE_LABELS: Record<BlockerType, string> = {
  AWAITING_NPD: 'Awaiting NPD content',
  MISSING_STAGING: 'Missing staging URL / clone',
  NAMING_DECISION: 'Naming / content decision',
  DESIGN_ASSETS: 'Design assets',
  HUBSPOT_TECH: 'HubSpot / technical issue',
};

/** Only two of the stored severities are used for blockers: Normal (WARNING) and Critical. */
export const BLOCKER_SEVERITIES = ['WARNING', 'CRITICAL'] as const;
export type BlockerSeverity = (typeof BLOCKER_SEVERITIES)[number];
export const BLOCKER_SEVERITY_LABELS: Record<BlockerSeverity, string> = {
  WARNING: 'Normal',
  CRITICAL: 'Critical',
};
