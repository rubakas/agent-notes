# Loop mode

`/review loop` schedules the PR tick every hour in this session, with the session's cron tools. If `CronList`, `CronCreate` or `CronDelete` are not in the tool list, fetch their schemas first (ToolSearch, `select:CronList,CronCreate,CronDelete`).

The job's prompt is exactly `/review loop tick`. That text is how this skill tells its own job from any other job in the session, so `stop` and the duplicate check look for it and for nothing else.

## `loop`: start

1. Check that the per-repository config exists: `~/.config/agent-notes/review/repos/<owner>__<repo>.json`, with `<owner>/<repo>` from `gh repo view --json nameWithOwner`. If it does not, stop and name the expected path: a tick without it only fails every hour. Then call `CronList`. If a job whose prompt is exactly `/review loop tick` already exists, say so (give its schedule and next run) and stop. Do not create a second one and do not run a tick.
2. Otherwise call `CronCreate` with `cron: "7 * * * *"`, `recurring: true`, `prompt: "/review loop tick"`.
3. Report from the tool result: the next run time, that the job lives only in this session (closing it or ending the session drops the job), and that it expires after 30 days.
4. Then run one tick now, as the first tick.

## `loop tick`

The tick is the scan of open PRs: follow `references/pr-mode.md` from step 1 with the `scan` command, with no PR number. It is written into the job's prompt by step 2 above. When the scan returns several PRs to review, take them as `references/pr-mode.md` says under Several PRs (`batch.mjs plan` with their numbers: a base PR first, at most 2 at a time, a summary table at the end). If a user types it, treat it as a tick all the same: it only runs the same read-only review.

## `loop stop`

`CronList`, then `CronDelete` each job whose prompt is exactly `/review loop tick`. Report what was deleted, or that there was none. A tick that is running now finishes; its lock is released by its own `done` or `fail`.

## `loop status`

1. `CronList`: say whether a `/review loop tick` job exists, its schedule and next run.
2. Read `<root>/tmp/pr-review/INDEX.md` (`<root>` is `git rev-parse --show-toplevel` from the session's cwd) and summarise it: PRs reviewed, the verdicts, PRs with pending items (suite pending, failed, new comments, in progress), and closed PRs that still have a worktree with their cleanup commands. If the file does not exist, say no review has run yet.
