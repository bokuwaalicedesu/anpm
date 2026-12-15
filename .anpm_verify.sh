#!/usr/bin/env bash
# Full verification: Release CTest, isolated per-module Python sweep, ldd audit.
cd /home/david/projects/anpm
LOG=/tmp/anpm_verify.log
: > "$LOG"
{
echo "=================== RELEASE CHECK ==================="
bash scripts/dev.sh check 2>&1 | tail -n 45
echo "=================== PYTHON SWEEP ==================="
passed=0; failed=0; fail_list=""; total_tests=0
for f in tests/test_*.py; do
    mod="tests.$(basename "$f" .py)"
    out=$(bash scripts/dev.sh run env PYTHONPATH=scripts:tests python -m unittest "$mod" 2>&1)
    rc=$?
    n=$(printf '%s\n' "$out" | grep -oE '^Ran [0-9]+ test' | grep -oE '[0-9]+' | tail -n 1)
    total_tests=$((total_tests + ${n:-0}))
    if [ "$rc" -eq 0 ]; then
        passed=$((passed + 1))
    else
        failed=$((failed + 1)); fail_list="$fail_list $mod"
        echo "=== FAIL: $mod ==="
        printf '%s\n' "$out" | tail -n 30
    fi
done
echo "SWEEP SUMMARY: modules_passed=$passed modules_failed=$failed tests_run=$total_tests"
if [ -n "$fail_list" ]; then echo "FAILED MODULES:$fail_list"; fi
echo "=================== LDD AUDIT ==================="
checkout=$(printf '%s' "/home/david/projects/anpm" | sha256sum | cut -c1-12)
build="$HOME/.cache/anpm/$checkout/build-Release"
for b in "$build"/libanpm_*.so "$build"/anpm-race "$build"/anpm-portable-server "$build"/anpm-consolidate "$build"/anpm-serve "$build"/anpm-train; do
    if ldd "$b" | grep -qi python; then echo "LIBPYTHON: $b"; else echo "ok  $(basename "$b")"; fi
done
ls -d /tmp/anpm_sub_* 2>/dev/null || echo "no stray /tmp/anpm_sub_* dirs"
echo "VERIFY DONE"
} >> "$LOG" 2>&1
