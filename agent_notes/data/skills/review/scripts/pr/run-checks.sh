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
#
# Suite and lint runs of one repository never overlap (the PR worktrees share a test database): they take a lock, one per
# config file, a directory under ${TMPDIR:-/tmp}. A second caller prints one line, "waiting for the checks of PR #<x>",
# and polls until the lock is free. The lock is stale, and taken over, when the pid that holds it is gone or it is older
# than the config's "checksTimeoutSeconds" (default 3600). After RUN_CHECKS_WAIT_SECONDS (default 1800) of waiting the
# script gives up: it prints "checks not run: another run held the lock", writes <logdir>/checks-not-run.txt and exits 4.
# The config key "parallel_checks": true turns the lock off, for repositories whose suites are isolated.
# RUN_CHECKS_POLL_SECONDS (default 5) is the polling interval. The setup phase takes no lock.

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

config_value() {
  node -e '
    const c = JSON.parse(require("fs").readFileSync(process.argv[1], "utf8"));
    const v = c[process.argv[2]];
    console.log(v === undefined ? "" : String(v));
  ' "$config" "$1"
}

lock=
release_lock() {
  [[ -n $lock && -f $lock/pid && $(<"$lock/pid") == $$ ]] && rm -rf "$lock"
  return 0
}

take_lock() {
  [[ $(config_value parallel_checks) == true ]] && return 0
  local key=$(print -rn -- "${config:A}" | cksum | cut -d' ' -f1)
  local dir=${TMPDIR:-/tmp}
  lock=${dir%/}/agent-notes-review-checks-$key.lock
  local timeout=$(config_value checksTimeoutSeconds)
  [[ $timeout == <1-> ]] || timeout=3600
  local wait_limit=${RUN_CHECKS_WAIT_SECONDS:-1800} poll=${RUN_CHECKS_POLL_SECONDS:-5}
  local waited=0 told=0 holder started now
  while true; do
    if mkdir "$lock" 2>/dev/null; then
      print $$ > "$lock/pid"
      print "PR #${worktree:t}" > "$lock/pr"
      date +%s > "$lock/started"
      return 0
    fi
    holder=$(<"$lock/pid" 2>/dev/null)
    started=$(<"$lock/started" 2>/dev/null)
    now=$(date +%s)
    # A lock with no pid yet is one being made right now: it counts as held.
    if [[ -n $holder ]] && { ! kill -0 "$holder" 2>/dev/null || { [[ -n $started ]] && (( now - started > timeout )); }; }; then
      # Stale: moved aside in one step, so of several callers only one takes it over.
      mv "$lock" "$lock.stale.$$" 2>/dev/null && rm -rf "$lock.stale.$$"
      continue
    fi
    if (( waited >= wait_limit )); then
      local why="checks not run: another run held the lock ($(<"$lock/pr" 2>/dev/null), pid $holder)"
      print "$why" > "$logdir/checks-not-run.txt"
      print "$why"
      lock=
      exit 4
    fi
    if (( ! told )); then
      print "waiting for the checks of $(<"$lock/pr" 2>/dev/null || print another run)"
      told=1
    fi
    sleep $poll
    waited=$(( waited + poll ))
  done
}

# The traps are set here, not in take_lock: in zsh an EXIT trap set inside a function runs when the function returns.
trap release_lock EXIT
trap 'exit 130' INT TERM
[[ $only == setup ]] || take_lock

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
