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
$PY tools/inplace/text_edit.py "$I/$V-colours.pdf" "$I/$V-text.pdf" "$J/approved-change-map.md" | tee "$I/$V-edits.log"
# a line in a font with no installed file (retail-vayu-edge 2026-12-07: Gotham-Bold) cannot be edited; re-set in Trebuchet
# first, then edit (both rows applied in the test); the usual order stays for every other PDF.
# Also a line that grew "into free space" in a narrow source face (liberty p1 2026-12-11: fitted in Gotham Light
# Condensed, then the wider Trebuchet re-set ran into the next column): measured again in Trebuchet, it wraps
if grep -q "UNSUPPORTED FONT\|into free space" "$I/$V-edits.log"; then
  pg=$(grep "UNSUPPORTED FONT\|into free space" "$I/$V-edits.log" | sed -n 's/.* p\([0-9]*\):.*/\1/p' | sort -u | paste -sd, -)   # those pages only
  # hidden placeholder rows go first: once re-set, the hidden text shares the visible text's font (multichannel p20)
  $PY tools/inplace/text_edit.py hidden "$I/$V-colours.pdf" "$I/$V-hid.pdf" "$J/approved-change-map.md" > /dev/null
  $PY tools/inplace/font_swap.py "$I/$V-hid.pdf" "$I/$V-swapped.pdf" "$pg"; rm -f "$I/$V-hid.pdf"
  $PY tools/inplace/text_edit.py "$I/$V-swapped.pdf" "$I/$V-text.pdf" "$J/approved-change-map.md"; rm -f "$I/$V-swapped.pdf"
fi
rm -f "$I/$V-edits.log"
$PY tools/inplace/font_swap.py "$I/$V-text.pdf" "$I/$V-fonts.pdf"; mv "$I/$V-fonts.pdf" "$I/$V-text.pdf"   # brand font: Trebuchet MS (a crash stops the build: set -e)
$PY tools/inplace/design.py apply "$I/$V-text.pdf" "$I/$V-design.pdf" "$I/design.json"
$PY tools/inplace/contrast_fix.py "$I/$V-design.pdf" "$I/$V-contrast.pdf"; mv "$I/$V-contrast.pdf" "$I/$V-design.pdf"   # AA on the final backgrounds
$PY tools/inplace/embed_fonts.py "$I/$V-design.pdf" "$I/$V.pdf"
t1=$(date +%s)
rc=0; $PY tools/inplace/qa.py "$J" "$I/$V.pdf" || rc=$?   # QA failure must fail the run (FINAL-PLAN P1)
echo "build $((t1 - t0))s, QA $(( $(date +%s) - t1 ))s -> $I/$V.pdf (QA exit $rc)"
exit $rc
