#!/bin/sh
# Every test of every part, at the same time. ./test.sh <module> runs one part: crew, on-call, github-prs, jira, slack, drafts or claude-usage.
cd "$(dirname "$0")"; out=$(mktemp -d); part="${1:-all}"; py="${PYTHON:-python3}"  # PYTHON: another one than the first in PATH
run() { name=$1; shift; ( "$@" >"$out/$name" 2>&1; echo $? >"$out/$name.code" ) & }
case "$part" in all|crew)
  for t in crew/tests/test_*.py tests/test_*.py; do run "$(basename "$t")" "$py" "$t"; done
  for t in crew/tests/*.mjs; do run "$(basename "$t")" node "$t"; done ;; esac
case "$part" in all|on-call) run on-call make -s -C modules/on-call test
  for t in modules/on-call/tests/*.mjs; do run "on-call $(basename "$t")" node "$t"; done ;; esac
for m in github-prs jira slack drafts; do case "$part" in all|$m) for t in modules/$m/tests/test_*.py; do run "$(basename "$t")" "$py" "$t"; done; [ "$m" = slack ] || [ "$m" = drafts ] || run outside.mjs node kit/tests/outside.mjs ;; esac; done
case "$part" in all|claude-usage) run test_usage.py "$py" modules/claude-usage/tests/test_usage.py; run usage.mjs node modules/claude-usage/tests/usage.mjs ;; esac
wait; bad=0; n=0
for c in "$out"/*.code; do
  [ -e "$c" ] || { echo "No such part: $part"; exit 2; }
  f=${c%.code}; n=$((n + 1))
  if [ "$(cat "$c")" = 0 ]; then echo "ok   $(basename "$f")"; else bad=$((bad + 1)); echo "FAIL $(basename "$f")"; tail -60 "$f"; fi
done
echo "$((n - bad)) of $n passed"; [ "$bad" = 0 ]
