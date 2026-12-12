# Privacy Policy

agent-notes is a local development tool. It does not collect, store, or transmit any personal data.

## What runs locally

- All agents and skills execute within Claude Code on your machine
- Claude Code handles all API calls to Anthropic directly — agent-notes has no visibility into these calls
- With the Built-in memory option, agent-notes writes no memory files; Claude Code's own memory works as it does without agent-notes
- The brain (if you choose Brain as the Memory option) stores, on your machine only, text from your sessions: your prompts, the assistant's replies, the paths of files you edited and the commands that were run. A redaction pass removes common secret patterns (keys, tokens, `NAME=value` assignments) before anything is written, but it is pattern-based and can miss some. The notes are Markdown files in the brain folder (default `~/Obsidian/agent-notes-brain`, or the folder you chose), and a derived search index sits in `~/.cache/agent-notes/brain/`. Nothing is sent anywhere. A repository that copies another project's git remote is treated as that project and can recall its notes, so do not open untrusted repositories with the brain on. To turn it off, set the Memory option to Built-in (`agent-notes config memory`); this removes the brain hooks. The brain folder and its notes stay. To erase what it holds, delete the brain folder and the index directory.
- Configuration files are stored in `~/.config/agent-notes/` on your machine

## What we do not do

- No analytics or telemetry
- No data collection of any kind
- No external network requests from agent-notes itself
- No account required

## Contact

Eugene Naumov — min.verkligheten@gmail.com
