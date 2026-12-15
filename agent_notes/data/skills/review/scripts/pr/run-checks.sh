#!/bin/zsh
# Runs the config's setup, suite and lint commands for a PR worktree, one log file each.
# Usage: run-checks.sh (--fork|--same-repo) <worktree> <logdir> <config.json> [setup|suite|lint]
# The optional last argument runs only that phase; without it, suite and lint run.
# The first argument is required and says where the PR comes from. --fork marks a PR whose head
# repository differs from its base repository, or whose origin is unknown: its code is not
# trusted, so nothing runs unless the config sets "runChecksOnForks": true. The skip is written
# to <logdir>/checks-skipped.txt and printed. Any other first argument exits 2.
# Every log ends with EXIT=<code>. Output goes to files, never a pipe, so codes stay real.
# Exits 0 when every command ran, whatever their codes; judge green by the EXIT lines. Exit 4: the lock was held for
# the whole wait. Exit 2 also means the lock
# directory (TMPDIR) cannot be used: it is missing or not writable. Exit 5: a command ran longer than the limit and was killed (its log ends with EXIT=124).
#
# Every command runs in a process group of its own (the perl wrapper below), in the background, and this script waits for it: a TERM
# or INT sent to this script kills the group at once and releases the lock, and the config's "checksTimeoutSeconds"
# (default 3600) is a limit on each command, enforced by the wrapper, which keeps enforcing it if this script is killed. After TERM the
# group gets RUN_CHECKS_KILL_GRACE_SECONDS (a whole number, default 5) to exit before it is killed, here and in the wrapper.
#
# Suite and lint runs of one repository never overlap (the PR worktrees share a test database): they take a lock, one per
# config file, a directory under ${TMPDIR:-/tmp}. A second caller prints one line, "waiting for the checks of PR #<x>",
# and polls until the lock is free. The lock names the script (pid and start time) and the group of the command that is
# running (pgid); it is held while the script is alive or any process of that group is, so a suite that outlives a killed
# script still holds it. It is stale, and taken over, only when both are gone; a lock directory with no pid file (its
# creator died before writing it) is stale once it is older than RUN_CHECKS_GRACE_SECONDS (default 10). Creating the lock and
# taking over a stale one are serialised by an fcntl lock on the file "<lock>.takeover" (zsystem flock): whoever holds it
# creates the lock, or judges the holder and removes the lock only if that holder is dead right then, so a lock that was
# replaced in the meantime is never removed. The kernel drops that lock when its holder dies, and it is released before
# the suite runs. The file itself stays in the directory (a symbolic link there is refused, exit 2). A caller waits for it, in
# one-second slices so TERM and INT still act at once, at most as long as RUN_CHECKS_WAIT_SECONDS allows, and then gives up
# like any other waiter. After
# RUN_CHECKS_WAIT_SECONDS (default 1800) of waiting the script gives up: it prints "checks not run: another run held the
# lock", writes <logdir>/checks-not-run.txt and exits 4.
# The config key "parallel_checks": true turns the lock off, for repositories whose suites are isolated.
# RUN_CHECKS_POLL_SECONDS (default 5) is the polling interval. The setup phase takes no lock.

setopt extendedglob
zmodload -F zsh/stat b:zstat
zmodload zsh/system
zmodload zsh/mathfunc
zmodload -F zsh/datetime p:EPOCHSECONDS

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

# The wrapper: becomes a session and group leader, writes its group id to the lock's pgid file before anything runs, runs
# the command, and enforces the time limit (TERM to the group, KILL to every other process of the session
# RUN_CHECKS_KILL_GRACE_SECONDS (default 5) later, exit status 124). Otherwise its exit status is the command's (128 + n for a signal n). It keeps the limit when this
# script is killed. Arguments: <pgid file or empty> <seconds> <directory> <command> [<arg>...].
group_run_code='
use strict;
use warnings;
use POSIX ();
my ($pgfile, $timeout, $dir, @cmd) = @ARGV;
my $kill_env = $ENV{RUN_CHECKS_KILL_GRACE_SECONDS} // "";
my $kill_grace = ($kill_env =~ /^[0-9]{1,4}$/ && $kill_env + 0 >= 1 && $kill_env + 0 <= 3600) ? $kill_env + 0 : 5;
POSIX::setsid() or die "setsid: $!\n";
if ($pgfile ne "") {
  if (open(my $fh, ">", $pgfile)) { print {$fh} "$$\n"; close($fh); }
}
chdir($dir) or die "chdir $dir: $!\n";
my $pid = fork();
die "fork: $!\n" unless defined $pid;
if ($pid == 0) { open(STDIN, "<", "/dev/null"); exec(@cmd) or exit 127; }
my $timed_out = 0;
$SIG{TERM} = sub { };
$SIG{ALRM} = sub {
  if ($timed_out) {
    my @others = grep { $_ != $$ } split(/\s+/, `pgrep -s $$ 2>/dev/null`);
    kill("KILL", @others) if @others;
    kill("KILL", $pid);
  } else {
    $timed_out = 1;
    kill("TERM", -$$);
    alarm($kill_grace);
  }
};
alarm($timeout) if $timeout > 0;
my $status;
while (1) {
  my $got = waitpid($pid, 0);
  if ($got == $pid) { $status = $?; last; }
  last if $got == -1 && $! != POSIX::EINTR();
}
alarm(0);
exit(124) if $timed_out;
exit(1) unless defined $status;
exit($status & 127 ? 128 + ($status & 127) : $status >> 8);
'

# slurp <variable> <file>: the first line of a file, or empty. A file that is not there (another caller removed the lock
# a moment ago) is not an error and prints nothing: the redirect is inside the braces, whose stderr is closed.
slurp() {
  local value=
  { read -r value < "$2"; } 2>/dev/null
  typeset -g "$1=$value"
}

# start_of <pid>: when the process started, `ps -o lstart=` with its padding squeezed (ps pads the line with spaces, and a
# value read back from a file has none). A pid that was reused has another start time.
start_of() {
  local s
  s=$(ps -o lstart= -p "$1" 2>/dev/null)
  print -r -- "${(j: :)${(s: :)s}}"
}

timeout=$(config_value checksTimeoutSeconds)
[[ $timeout == <1-> ]] || timeout=3600
grace=${RUN_CHECKS_GRACE_SECONDS:-10}
# The kill grace in whole seconds: one to four digits (leading zeros are decimal), 1 to 3600, else 5. The perl wrapper applies the same rule.
normalise_kill_grace() {
  local v=$1
  [[ $v =~ '^[0-9]{1,4}$' ]] || { print 5; return; }
  v=$(( 10#$v ))
  (( v >= 1 && v <= 3600 )) || v=5
  print $v
}
kill_grace=$(normalise_kill_grace "${RUN_CHECKS_KILL_GRACE_SECONDS:-5}")
export RUN_CHECKS_KILL_GRACE_SECONDS=$kill_grace

lock=
have_lock=0
mutex_fd=
child_pgid=
timed_out=0

# TERM, then KILL after RUN_CHECKS_KILL_GRACE_SECONDS (default 5), to the whole group of the command that is running.
kill_group() {
  [[ -n $child_pgid ]] || return 0
  local i=0
  kill -TERM -- -$child_pgid 2>/dev/null
  while kill -0 -- -$child_pgid 2>/dev/null && (( i < kill_grace * 10 )); do
    sleep 0.1
    i=$(( i + 1 ))
  done
  kill -KILL -- -$child_pgid 2>/dev/null
  child_pgid=
  return 0
}

release_lock() {
  drop_mutex
  if (( have_lock )) && [[ -n $lock ]]; then
    local holder=
    slurp holder "$lock/pid"
    [[ -z $holder || $holder == $$ ]] && rm -rf "$lock"
  fi
  have_lock=0
  return 0
}

cleanup() {
  kill_group
  release_lock
}

# Is the lock stale: no live script (same pid and start time) and no live process in the group it names?
# A lock with no pid file is one whose creator has not written it yet, or died before it did: stale after the grace.
lock_is_stale() {
  local pid= lstart= pgid= now_start= mtime=
  slurp pid "$lock/pid"
  if [[ -z $pid ]]; then
    mtime=$(zstat +mtime -- "$lock" 2>/dev/null) || return 1
    (( $(date +%s) - mtime > grace ))
    return
  fi
  slurp lstart "$lock/lstart"
  slurp pgid "$lock/pgid"
  if kill -0 "$pid" 2>/dev/null; then
    now_start=$(start_of "$pid")
    # A live pid whose start time cannot be read is a holder that is exiting: not stale.
    [[ -z $lstart || -z $now_start || $now_start == $lstart ]] && return 1
  fi
  [[ -n $pgid ]] && kill -0 -- -$pgid 2>/dev/null && return 1
  return 0
}

# Take the mutex, an fcntl lock on the file "<lock>.takeover", waiting until the epoch second $1. The wait is made of
# one-second slices, so a TERM or INT is acted on within a second. 0: held. 1: the file cannot be used. 2: timed out.
# 3: the file is a symbolic link. The file is created again before each slice, in case a cleaner removed it. The
# descriptor is closed on exec, and the kernel drops the lock if this script dies holding it.
take_mutex() {
  local deadline=$1 rc
  while true; do
    [[ -L "$lock.takeover" ]] && return 3
    { : >> "$lock.takeover" } 2>/dev/null || return 1
    zsystem flock -t 1 -f mutex_fd "$lock.takeover" 2>/dev/null
    rc=$?
    (( rc == 0 )) && return 0
    (( rc == 2 )) || return 1
    (( EPOCHSECONDS >= deadline )) && return 2
  done
}
drop_mutex() {
  [[ -n $mutex_fd ]] && zsystem flock -u $mutex_fd 2>/dev/null
  mutex_fd=
  return 0
}

not_run() {
  print "$1" > "$logdir/checks-not-run.txt"
  print "$1"
  exit $2
}

take_lock() {
  [[ $(config_value parallel_checks) == true ]] && return 0
  local key=$(print -rn -- "${config:A}" | cksum | cut -d' ' -f1)
  local dir=${TMPDIR:-/tmp}
  lock=${dir%/}/agent-notes-review-checks-$key.lock
  local wait_limit=${RUN_CHECKS_WAIT_SECONDS:-1800} poll=${RUN_CHECKS_POLL_SECONDS:-5}
  local waited=0 told=0 holder= whose= budget rc
  local unusable="checks not run: the lock directory ${dir%/} cannot be used (missing or not writable)"
  while true; do
    # Creating the lock and removing a stale one both happen under the mutex, so the judgement "stale" and the removal
    # can never straddle another caller's mkdir.
    # The budget is what is left of the wait, at least a second and at most a day.
    budget=$(( wait_limit - waited ))
    (( budget > 86400 )) && budget=86400
    budget=$(( int(budget + 0.999) ))
    (( budget >= 1 )) || budget=1
    take_mutex $(( EPOCHSECONDS + budget ))
    rc=$?
    (( rc == 1 )) && not_run "$unusable" 2
    (( rc == 3 )) && not_run "checks not run: ${lock}.takeover is a symbolic link" 2
    if (( rc == 0 )); then
      if mkdir "$lock" 2>/dev/null; then
        have_lock=1
        print "PR #${worktree:t}" > "$lock/pr"
        start_of $$ > "$lock/lstart"
        date +%s > "$lock/started"
        # The pid file comes last and appears whole: its presence says the lock names this script.
        print $$ > "$lock/pid.tmp" && mv "$lock/pid.tmp" "$lock/pid"
        drop_mutex
        return 0
      fi
      if lock_is_stale; then
        rm -rf "$lock"
        drop_mutex
        continue
      fi
      drop_mutex
    else
      # The mutex stayed held for the whole budget: give up like a waiter whose time is up.
      slurp holder "$lock/pid"
      slurp whose "$lock/pr"
      not_run "checks not run: another run held the lock (${whose:-another run}, pid ${holder:-unknown})" 4
    fi
    slurp holder "$lock/pid"
    slurp whose "$lock/pr"
    if (( waited >= wait_limit )); then
      not_run "checks not run: another run held the lock (${whose:-another run}, pid ${holder:-unknown})" 4
    fi
    if (( ! told )); then
      print "waiting for the checks of ${whose:-another run}"
      told=1
    fi
    sleep $poll
    waited=$(( waited + poll ))
  done
}

# The traps are set here, not in take_lock: in zsh an EXIT trap set inside a function runs when the function returns.
trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM HUP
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
  local label=$1 cmd=$2 log=$3 dir=$4 rc
  print "\$ $cmd" > "$log"
  # In its own group, in the background, waited for: a signal to this script interrupts the wait and the trap kills the
  # group. The lock's pgid file is written by the wrapper before the command starts. stdin is closed.
  perl -e "$group_run_code" -- "${lock:+$lock/pgid}" "$timeout" "$dir" zsh -c "$cmd" < /dev/null >> "$log" 2>&1 &
  child_pgid=$!
  wait $child_pgid
  rc=$?
  child_pgid=
  if (( rc == 124 )); then
    timed_out=1
    print "checks timed out after $timeout s" >> "$log"
    print "checks timed out after $timeout s ($label)"
  fi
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
  (( timed_out )) && exit 5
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
  run_one "lint $i" "$cmd" "$logdir/lint-$(printf %02d $i).log" "$worktree"
done

if [[ -n $suite_log ]]; then
  summary=$(grep -E '^Summary:' "$suite_log" | tail -n 1)
  print "${summary:-Summary: (no Summary: line in $suite_log)}"
fi
(( timed_out )) && exit 5
exit 0
