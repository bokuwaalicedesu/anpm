#!/usr/bin/env bash
# Sanitizer CTest + headless CLI smoke tests on a temp copy + live-store integrity check.
cd /home/david/projects/anpm
LOG=/tmp/anpm_verify2.log
: > "$LOG"
{
echo "=================== LIVE STORE (before) ==================="
LIVE="$HOME/.local/state/anpm/pathways"
echo "apm=$(find "$LIVE" -maxdepth 1 -name '*.apm' | wc -l) acl=$(find "$LIVE" -name '*.acl' | wc -l)"
echo "newest file in live store:"; find "$LIVE" -type f -printf '%TY-%Tm-%Td %TH:%TM %p\n' | sort | tail -n 3
BEFORE=$(find "$LIVE" -type f -name '*.apm' -exec sha256sum {} + | sort | sha256sum)

echo "=================== CLI SMOKE (temp copy) ==================="
TMP=$(mktemp -d /tmp/anpm_smoke_XXXX)
cp -a "$LIVE" "$TMP/pathways"
checkout=$(printf '%s' "/home/david/projects/anpm" | sha256sum | cut -c1-12)
B="$HOME/.cache/anpm/$checkout/build-Release"
"$B/anpm-serve" --store "$TMP/pathways" --check-live
"$B/anpm-serve" --store "$TMP/pathways" --check-live --offline --prompt "What day is tomorrow?" --reference 2026-12-31T15:30:00+00:00 --zone Asia/Tokyo
"$B/anpm-serve" --store "$TMP/pathways" --check-live --offline --prompt "Factor 6x + 9."
"$B/anpm-serve" --store "$TMP/pathways" --check-live --offline --prompt "Convert 100 C to F."
"$B/anpm-train" --store "$TMP/pathways" --status | head -c 600; echo
"$B/anpm-train" --store "$TMP/pathways" --evidence-audit | head -c 600; echo
"$B/anpm-consolidate" --help 2>&1 | head -n 5
rm -rf "$TMP"

echo "=================== LIVE STORE (after) ==================="
AFTER=$(find "$LIVE" -type f -name '*.apm' -exec sha256sum {} + | sort | sha256sum)
if [ "$BEFORE" = "$AFTER" ]; then echo "live .apm checkpoints unchanged"; else echo "LIVE STORE CHANGED"; fi

echo "=================== SANITIZE ==================="
bash scripts/dev.sh sanitize 2>&1 | tail -n 35
ls -d /tmp/anpm_sub_* /tmp/anpm_smoke_* 2>/dev/null || echo "no stray temp dirs"
echo "VERIFY2 DONE"
} >> "$LOG" 2>&1
