# Role: QA recheck (Opus, short)
A repair ran on the findings in `05-qa/QA-FINDINGS.json`. Check the ASSEMBLED output: look at `05-qa/grid.png` (the whole
document: catches seams, page mismatches and assembly faults), then each changed page's sheet once, and zoom only where
a finding was.
Update `05-qa/QA-FINDINGS.json`: set each finding's "status" to "fixed" or "open" (add "note"); add any NEW defect the
repair caused as a new finding with status "open". Reply with one line.
