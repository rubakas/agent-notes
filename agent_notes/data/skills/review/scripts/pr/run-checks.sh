#!/bin/zsh
# Runs the config's suite and lint commands inside a PR worktree, one log file each.
# Usage: run-checks.sh [--fork] <worktree> <logdir> <config.json> [suite|lint]
# The optional last argument runs only that half.
# --fork marks a PR whose head repository differs from its base repository. Its code is
# not trusted: nothing runs unless the config sets "runChecksOnForks": true, and the skip
# is written to <logdir>/checks-skipped.txt and printed.
# Every log ends with EXIT=<code>. Output goes to files, never a pipe, so codes stay real.
# Exits 0 when every command ran, whatever their codes; judge green by the EXIT lines.

setopt extendedglob

fork=0
if [[ ${1:-} == --fork ]]; then
  fork=1
  shift
fi

if [[ $# -lt 3 || $# -gt 4 ]]; then
  print -u2 "usage: run-checks.sh [--fork] <worktree> <logdir> <config.json> [suite|lint]"
  exit 2
fi
worktree=$1 logdir=$2 config=$3 only=${4:-both}
[[ $only == (both|suite|lint) ]] || { print -u2 "last argument must be suite or lint"; exit 2 }
[[ -d $worktree ]] || { print -u2 "not a directory: $worktree"; exit 2 }
[[ -f $config ]] || { print -u2 "no config: $config"; exit 2 }
mkdir -p "$logdir" || exit 2

if (( fork )); then
  allowed=$(node -e '
    const c = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
    console.log(c.runChecksOnForks === true ? "yes" : "no");
  ' "$config")
  if [[ $allowed != yes ]]; then
    skipped="checks skipped: this PR comes from a fork (its head repository differs from its base repository), and the repository config does not set runChecksOnForks: true"
    print "$skipped" > "$logdir/checks-skipped.txt"
    print "$skipped"
    exit 0
  fi
fi

# One command per line; the config's commands contain no newlines.
read_cmds() {
  node -e '
    const c = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
    const key = process.argv[2];
    const v = key === "suite" ? (c.suite ? [c.suite] : []) : (c[key] || []);
    for (const cmd of v) console.log(cmd);
  ' "$config" "$1"
}

run_one() {
  local label=$1 cmd=$2 log=$3
  print "\$ $cmd" > "$log"
  # The cd stays in this subshell; stdin is closed so nothing waits on a prompt.
  ( cd "$worktree" && zsh -c "$cmd" ) < /dev/null >> "$log" 2>&1
  local rc=$?
  print "EXIT=$rc" >> "$log"
  print "$label: EXIT=$rc  $log"
}

suite_log=
for cmd in "${(@f)$(read_cmds suite)}"; do
  [[ -n $cmd && $only != lint ]] || continue
  suite_log=$logdir/suite.log
  run_one suite "$cmd" "$suite_log"
done

i=0
for cmd in "${(@f)$(read_cmds lint)}"; do
  [[ -n $cmd && $only != suite ]] || continue
  i=$((i + 1))
  slug=${${cmd//[^A-Za-z0-9]##/-}[1,40]}
  run_one "lint $i" "$cmd" "$logdir/lint-$(printf %02d $i)-$slug.log"
done

if [[ -n $suite_log ]]; then
  summary=$(grep -E '^Summary:' "$suite_log" | tail -n 1)
  print "${summary:-Summary: (no Summary: line in $suite_log)}"
fi
exit 0
