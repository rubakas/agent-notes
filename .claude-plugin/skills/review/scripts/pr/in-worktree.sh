#!/bin/zsh
# Runs one command from a PR worktree's root. The directory change lives here so the
# session never cds. Usage: in-worktree.sh <worktree> <command> [args...]

usage="usage: in-worktree.sh <worktree> <command> [args...]  (runs the command from the worktree's root; exit 2 on bad input)"
[[ ${1:-} == (--help|-h) ]] && { print "$usage"; exit 0 }
if [[ $# -lt 2 ]]; then
  print -u2 "$usage"
  exit 2
fi
worktree=$1
shift
[[ -d $worktree ]] || { print -u2 "not a directory: $worktree"; exit 2 }
cd "$worktree" || exit 2
exec "$@"
