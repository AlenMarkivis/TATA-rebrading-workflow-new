// The screens from PRD §7 plus the Sheet (S2), with the build milestone that delivers each one
// (IMPLEMENTATION_PLAN.md §2). Shared so the web shell and API agree on routes.

export interface Screen {
  path: string;
  title: string;
  milestone: string;
  summary: string;
}

export const SCREENS: readonly Screen[] = [
  {
    path: '/',
    title: 'Dashboard',
    milestone: 'M7',
    summary: 'Project health, milestones, capacity and what needs attention.',
  },
  {
    path: '/sheet',
    title: 'Sheet',
    milestone: 'S2',
    summary:
      'The Phase-1 sheet, live: every page, its items and reviews; click a page for details.',
  },
  {
    path: '/my-assignments',
    title: 'My Assignments',
    milestone: 'M5',
    summary: 'Your pages, due dates and quick status updates.',
  },
  {
    path: '/pages',
    title: 'Page inventory',
    milestone: 'M4',
    summary: 'Every in-scope page, searchable and filterable.',
  },
  {
    path: '/planner',
    title: 'Workload planner',
    milestone: 'M8',
    summary: 'Capacity-aware assignment recommendations for approval.',
  },
  { path: '/qc', title: 'QC queue', milestone: 'M4', summary: 'Bundles awaiting QC-1 and QC-2.' },
  {
    path: '/activity',
    title: 'Daily activity',
    milestone: 'M5',
    summary: 'Append-only log of work, QC and blockers.',
  },
  {
    path: '/alerts',
    title: 'Alerts & blockers',
    milestone: 'M9',
    summary: 'Your alerts and the blocker register.',
  },
  {
    path: '/imports',
    title: 'Data imports',
    milestone: 'M3',
    summary: 'Upload, preview and apply spreadsheet updates.',
  },
  {
    path: '/reports',
    title: 'Reports',
    milestone: 'M7',
    summary: 'Weekly summary, burndown and exports.',
  },
  {
    path: '/admin',
    title: 'Administration',
    milestone: 'M10',
    summary: 'Users, capacity, holidays, milestones and settings.',
  },
];
