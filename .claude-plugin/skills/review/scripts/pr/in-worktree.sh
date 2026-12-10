#!/bin/zsh
# Runs one command from a PR worktree's root. The directory change lives here so the
# session never cds. Usage: in-worktree.sh <worktree> <command> [args...]

if [[ $# -lt 2 ]]; then
  print -u2 "usage: in-worktree.sh <worktree> <command> [args...]"
  exit 2
fi
worktree=$1
shift
[[ -d $worktree ]] || { print -u2 "not a directory: $worktree"; exit 2 }
cd "$worktree" || exit 2
exec "$@"
