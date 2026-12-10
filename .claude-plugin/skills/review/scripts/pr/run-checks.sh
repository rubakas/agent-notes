#!/bin/zsh
# Runs the config's setup, suite and lint commands for a PR worktree, one log file each.
# Usage: run-checks.sh (--fork|--same-repo) <worktree> <logdir> <config.json> [setup|suite|lint]
# The optional last argument runs only that phase; without it, suite and lint run.
# The first argument is required and says where the PR comes from. --fork marks a PR whose head
# repository differs from its base repository, or whose origin is unknown: its code is not
# trusted, so nothing runs unless the config sets "runChecksOnForks": true. The skip is written
# to <logdir>/checks-skipped.txt and printed. Any other first argument exits 2.
# Every log ends with EXIT=<code>. Output goes to files, never a pipe, so codes stay real.
# Exits 0 when every command ran, whatever their codes; judge green by the EXIT lines.

setopt extendedglob

usage="usage: run-checks.sh (--fork|--same-repo) <worktree> <logdir> <config.json> [setup|suite|lint]  (logs in <logdir>, each ending in EXIT=<code>; exit 2 on bad input)"
[[ ${1:-} == (--help|-h) ]] && { print "$usage"; exit 0 }
origin=${1:-}
[[ $origin == (--fork|--same-repo) ]] || { print -u2 "$usage"; exit 2 }
shift

if [[ $# -lt 3 || $# -gt 4 ]]; then
  print -u2 "$usage"
  exit 2
fi
worktree=$1 logdir=$2 config=$3 only=${4:-both}
[[ $only == (both|setup|suite|lint) ]] || { print -u2 "last argument must be setup, suite or lint"; exit 2 }
[[ -d $worktree ]] || { print -u2 "not a directory: $worktree"; exit 2 }
[[ -f $config ]] || { print -u2 "no config: $config"; exit 2 }
mkdir -p "$logdir" || exit 2

if [[ $origin == --fork ]]; then
  allowed=$(node -e '
    const c = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
    console.log(c.runChecksOnForks === true ? "yes" : "no");
  ' "$config")
  if [[ $allowed != yes ]]; then
    skipped="setup and checks skipped: this PR comes from a fork (its head repository differs from its base repository, or is unknown), and the repository config does not set runChecksOnForks: true"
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
  local label=$1 cmd=$2 log=$3 dir=$4
  print "\$ $cmd" > "$log"
  # The cd stays in this subshell; stdin is closed so nothing waits on a prompt.
  ( cd "$dir" && zsh -c "$cmd" ) < /dev/null >> "$log" 2>&1
  local rc=$?
  print "EXIT=$rc" >> "$log"
  print "$label: EXIT=$rc  $log"
}

if [[ $only == setup ]]; then
  n=${worktree:t}
  i=0
  for cmd in "${(@f)$(read_cmds setup)}"; do
    [[ -n $cmd ]] || continue
    i=$((i + 1))
    cmd=${cmd//\{n\}/$n}
    cmd=${cmd//\{worktree\}/${(q)worktree}}
    run_one "setup $i" "$cmd" "$logdir/setup-$(printf %02d $i).log" "$PWD"
  done
  exit 0
fi

suite_log=
for cmd in "${(@f)$(read_cmds suite)}"; do
  [[ -n $cmd && $only != lint ]] || continue
  suite_log=$logdir/suite.log
  run_one suite "$cmd" "$suite_log" "$worktree"
done

i=0
for cmd in "${(@f)$(read_cmds lint)}"; do
  [[ -n $cmd && $only != suite ]] || continue
  i=$((i + 1))
  slug=${${cmd//[^A-Za-z0-9]##/-}[1,40]}
  run_one "lint $i" "$cmd" "$logdir/lint-$(printf %02d $i).log" "$worktree"
done

if [[ -n $suite_log ]]; then
  summary=$(grep -E '^Summary:' "$suite_log" | tail -n 1)
  print "${summary:-Summary: (no Summary: line in $suite_log)}"
fi
exit 0
