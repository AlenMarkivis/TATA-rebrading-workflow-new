#!/usr/bin/env bash
# One PDF, in place: recolour -> wording edits (source capitals kept) -> designer fixes -> embed fonts -> QA.
# Needs jobs/<slug>/02-inplace/colour-map.json and design.json (see tools/inplace/design.py `list`).
# Usage: bash tools/inplace/run.sh <slug> <version, e.g. v3>
# Output: jobs/<slug>/02-inplace/<version>.pdf, QA in jobs/<slug>/02-inplace/qa/QA.md + sheet-pNN.png
set -euo pipefail
cd "$(dirname "$0")/../.."
S=$1; V=$2; J=jobs/$S; I=$J/02-inplace; PY="python -P -E"
t0=$(date +%s)
$PY tools/inplace/recolor.py "$J/00-source/source.pdf" "$I/$V-colours.pdf" "$I/colour-map.json" | tail -1
if [ -f "$I/outline-edits.json" ]; then   # outlined (vector) text: rows marked [outlined] in the change map
  $PY tools/inplace/outline_text.py apply "$I/$V-colours.pdf" "$I/$V-outlined.pdf" "$J/approved-change-map.md" "$I/outline-edits.json"
  mv "$I/$V-outlined.pdf" "$I/$V-colours.pdf"
fi
$PY tools/inplace/text_edit.py "$I/$V-colours.pdf" "$I/$V-text.pdf" "$J/approved-change-map.md"
$PY tools/inplace/font_swap.py "$I/$V-text.pdf" "$I/$V-fonts.pdf"; mv "$I/$V-fonts.pdf" "$I/$V-text.pdf"   # brand font: Trebuchet MS (a crash stops the build: set -e)
$PY tools/inplace/design.py apply "$I/$V-text.pdf" "$I/$V-design.pdf" "$I/design.json"
$PY tools/inplace/contrast_fix.py "$I/$V-design.pdf" "$I/$V-contrast.pdf"; mv "$I/$V-contrast.pdf" "$I/$V-design.pdf"   # AA on the final backgrounds
$PY tools/inplace/embed_fonts.py "$I/$V-design.pdf" "$I/$V.pdf"
t1=$(date +%s)
rc=0; $PY tools/inplace/qa.py "$J" "$I/$V.pdf" || rc=$?   # QA failure must fail the run (FINAL-PLAN P1)
echo "build $((t1 - t0))s, QA $(( $(date +%s) - t1 ))s -> $I/$V.pdf (QA exit $rc)"
exit $rc
