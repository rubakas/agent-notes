# Code-review report format — research report

Checked on 2026-12-09. Every source in the list at the end was fetched that day. Quotes are verbatim from the fetched text unless a note says otherwise. Anything I could not confirm from a primary source is marked **unverified** and repeated in the "Not verified" section. Recommendations 1–6 are my synthesis, not sourced fact.

## Summary

- **Every mature finding format has the same core.** A stable id, a one-line title, a severity, a location, a description of the problem, the impact, a fix and references. Vulnerability records, static-analysis results and pentest reports all converge on this.
- **The one-line title has a proven template.** The vulnerability-record template is "[problem] in [component] in [product] allows [actor] to [impact] via [vector]". An open advisory schema caps the one-line summary at about 120 characters.
- **Severity and priority are separate things.** Severity is the impact of the defect. Priority, risk and "does it block" are a decision made with more context. Reports should show severity and state the blocking rule separately.
- **"New in this change" versus "already there" is a first-class attribute.** Static-analysis formats carry it (`baselineState`), and review tools show only results on changed lines. A review-comment study found authors rate comments about unrelated existing code as not useful.
- **Readers act on findings that are understandable, actionable and trusted.** Published criteria for review-time checks allow at most 10% of results that the reader does not act on. A finding without a clear fix fails that bar.
- **Decision first.** Inverted-pyramid guidance and pentest report standards both put the conclusion and a findings table before the detail.
- **Missing information costs more than wrong information.** The main bug-report study found steps to reproduce, observed and expected behaviour, and stack traces are the most used items, and incomplete information is the most severe problem.
- **No primary source gives a numeric cap** on findings or report length. The caps in the recommendation are my own.

## Findings

### A. Vulnerability records

**CVE Record Format (CVE JSON 5.x).**

- A published record requires four top-level fields: `dataType`, `dataVersion`, `cveMetadata`, `containers` [S1].
- The CNA container requires `providerMetadata`, `descriptions`, `affected`, `references` [S1]. Its schema description says: "The CNA container must include the required information defined in the CVE Rules, which includes a product, version, problem type, prose description, and a reference." [S1]
- `problemTypes` is not in the schema's `required` list for that container, although the sentence above names a problem type as required by the CVE Rules [S1]. The schema and the rules differ on this point.
- A reference requires only `url`. A description requires `lang` and `value` [S1].
- The description template is in the schema itself: "[PROBLEMTYPE] in [COMPONENT] in [VENDOR] [PRODUCT] [VERSION] on [PLATFORMS] allows [ATTACKER] to [IMPACT] via [VECTOR]. OR [COMPONENT] in [VENDOR] [PRODUCT] [VERSION] [ROOT CAUSE], which allows [ATTACKER] to [IMPACT] via [VECTOR]." [S1]
- The CVE programme's phrasing guide gives the same two templates under "Generic Templates": "[VULNTYPE] in [COMPONENT] in [VENDOR] [PRODUCT] [VERSION] allows [ATTACKER] to [IMPACT] via [VECTOR]." [S2]

**CWE as the class field.**

- The schema's problem-type entry has an optional `cweId`: "CWE ID of the CWE that best describes this problemType entry." [S1]
- CWE is "a community-developed list of common software and hardware weaknesses" [S3]. It names the class of a defect, separate from the instance.

**CVSS v4.0.**

- Qualitative bands (Table 22): None 0.0, Low 0.1–3.9, Medium 4.0–6.9, High 7.0–8.9, Critical 9.0–10.0 [S4].
- The bands are optional: "The use of these qualitative severity ratings is optional, and there is no requirement to include them when publishing CVSS scores." [S4]
- Severity is not risk: "CVSS Base (CVSS-B) scores are designed to measure the severity of a vulnerability and should not be used alone to assess risk." [S5]
- The base score "represents only the intrinsic characteristics of a vulnerability and is independent of any factor associated with threat or the computing environment" [S5].

**Advisory schema (OSV, used by GitHub advisories).**

- Required: "The `id` and `modified` fields are required." Everything else is optional [S6].
- `summary`: "gives a one-line, English textual summary of the vulnerability. It is recommended that this field be kept short, on the order of no more than 120 characters." [S6]
- `details`: "gives additional English textual details about the vulnerability." It is Markdown [S6].
- `severity`, `affected` and `references` are separate structured fields. Reference types include ADVISORY, ARTICLE, REPORT, FIX, INTRODUCED, EVIDENCE and WEB [S6].
- GitHub's advisory guidance: "the information you provide is easier for other users to understand when you specify the ecosystem, package name, and affected versions using the standard formats." [S7]
- GitHub's guidance on advisory title and description wording: **unverified**. The page I fetched covers only ecosystem, package and versions.

### B. Static-analysis results

**SARIF 2.1.0 `result` object** [S8].

| Property | Requirement | Quoted definition |
|---|---|---|
| `ruleId` | conditional | "stable identifier of the rule that was evaluated to produce the result" |
| `level` | MAY | `"error"`: "a serious problem was found"; `"warning"`: "a problem was found"; `"note"`: "a minor problem or an opportunity to improve the code was found" |
| `message` | SHALL | "SHOULD provide sufficient details to allow an end user to resolve any problem that the result might indicate" |
| `locations` | SHOULD | "each of which specifies a location where the result occurred" |
| `fingerprints` | MAY | "a stable identifier for the result ... resistant to changes that do not affect the logical identity of the result, such as ... the line number where a result appears in a source file" |
| `partialFingerprints` | MAY | "contributes to the stable, unique identity, or 'fingerprint,' of the result" |
| `baselineState` | MAY | `"new"`, `"unchanged"`, `"updated"`, `"absent"`, relative to a baseline run |
| `fixes` | MAY | "an array of zero or more unique `fix` objects" |
| `suppressions` | MAY | listed as a `result` property (3.27.23); definition text not quoted here |

- The message must cover four things when available: the location, "The condition within the analysis target that led to the problem being reported", "The risks potentially associated with not fixing the problem", and "The full range of responses to the problem that the end user could take" [S8].
- `baselineState` exists "to allow (for example) a measurement of how many new results were introduced in the run, and how many previously existing results no longer appear." [S8]
- One location per result unless the fix needs all of them: "The `locations` array SHALL NOT contain more than one element unless the condition indicated by the result, if any, can only be corrected by making a change at every location specified in the array." [S8]

**How GitHub code scanning renders an alert.**

- Title: "Code scanning displays the message text as the title of the result. Only the first sentence of the message will be displayed when visible space is limited." [S9]
- Location is mandatory for display: "At least one location is required for code scanning to display a result." [S9]
- Severity: "All code scanning alerts have a level of `Error`, `Warning`, or `Note`." Security alerts also have "a security severity level of `Critical`, `High`, `Medium`, or `Low`." [S10]
- Content: "You can see the line of code that triggered the alert, as well as properties of the alert, such as the alert severity, security severity, and the nature of the problem. Alerts also tell you when the issue was first introduced. For alerts identified by CodeQL analysis, you will also see information on how to fix the problem." [S10]
- Rule metadata includes precision: "A string that indicates how often the results indicated by this rule are true." Values are `very-high`, `high`, `medium`, `low` [S9].
- Identity across runs: "To prevent duplicate alerts for the same problem, code scanning uses fingerprints to match results across various runs" [S9].
- In a pull request, new results on changed lines are shown: "Any new alerts on lines of code changed in the pull request are shown as annotations." [S11]
- The blocking rule is separate from the alert and is by severity: "If the code scanning results check finds any problems with a severity of `error`, `critical`, or `high`, the check fails" [S11].

### C. Bug and defect reports

**Bettenburg et al., "What makes a good bug report?" (survey, 466 responses)** [S12].

- Most used: "the most widely used items across projects are steps to reproduce, observed and expected behavior, stack traces, and test cases. Information rarely used by developers is hardware and severity."
- Most important: "steps to reproduce stand out clearly. Next in line are stack traces and test cases".
- Most damaging gaps: "The most severe problems were errors in steps to reproduce and incomplete information." A surveyed developer is quoted: "The biggest causes of delay are not wrong information, but absent information."
- The mismatch: "Most developers consider steps to reproduce, stack traces, and test cases as helpful, which are at the same time most difficult to provide for users."

**Severity versus priority (ISTQB glossary).**

- Severity: "The degree of impact that a defect has on the development or operation of a component or system." [S13]
- Priority: "The level of (business) importance assigned to an item, e.g., defect." [S13]
- These quotes come from an archived copy of the version 3 glossary. The current online glossary is a script-rendered page I could not read, so the current wording is **unverified**.

**IEEE 1044 and ISO/IEC/IEEE 29119-3 defect report fields**: **unverified**. Both standards are behind a paywall. I confirmed only that IEEE 1044-2009 exists and is listed by its publisher as inactive (search result, not a fetched page).

### D. Code-review practice

**Google engineering practices, "How to write code review comments"** [S14].

- "Consider labeling the severity of your comments, differentiating required changes from guidelines or suggestions."
- The labels: "Nit: This is a minor thing. Technically you should do it, but it won't hugely impact things." "Optional (or Consider): I think this may be a good idea, but it's not strictly required." "FYI: I don't expect you to do this in this CL, but you may find this interesting to think about for the future."
- Why: "without comment labels, authors may interpret all comments as mandatory, even if some comments are merely intended to be informational or optional."

**Conventional Comments** [S15].

- Format: `<label> [decorations]: <subject>` then `[discussion]`.
- Suggested labels: praise, nitpick, suggestion, issue, todo, question, thought, chore, note. Optional extras: typo, polish, quibble.
- "Nitpicks are trivial preference-based requests. These should be non-blocking by nature."
- "Issues highlight specific problems with the subject under review. ... It is strongly recommended to pair this comment with a suggestion. If you are not sure if a problem exists or not, consider leaving a question."
- Decorations: `(non-blocking)`, `(blocking)`, `(if-minor)`. `(blocking)`: "A comment with this decoration should prevent the subject under review from being accepted, until it is resolved."
- "Adhering to a consistent format improves reader's expectations and machine readability."
- This is a community convention, not a study. It carries no evidence of effect.

**Bosu, Greiler and Bird, "Characteristics of useful code reviews" (1.5 million comments, five projects)** [S16].

- "The interviewees rated almost 69% comments as either useful or somewhat useful. Most of the comments identifying functional defects ... were rated as 'Useful'."
- Not useful: "most of the 'Not useful' comments are either false positives (e.g., when a reviewer incorrectly indicates a problem in the code, perhaps due to lack of expertise) or don't fall into a predefined category".
- Questions and praise: of the extra categories, "1) questions from reviewers, 2) praise for the implementation", "The interviewees did not consider comments from the first two categories useful".
- Unrelated existing code: "these comments were about code that was not related to the change at all, but simply existed in the changed files. If immediate actions based on these comments are not foreseeable, authors rated such comments as not useful."
- Size: "as number of files in the change increases, the proportion of comments that are useful drops."
- The quotes in this block are reassembled from a two-column PDF text extraction. The wording is from the paper, but check line breaks against the PDF before citing further.

**Bacchelli and Bird, "Expectations, outcomes, and challenges of modern code review"** [S17].

- "while finding defects remains the main motivation for review, reviews are less about defects than expected and instead provide additional benefits such as knowledge transfer, increased team awareness, and creation of alternative solutions to problems."
- "code and change understanding is the key aspect of code reviewing".

### E. Report and summary design

**OWASP Web Security Testing Guide v4.2, Reporting** [S18].

- Order: Introduction (version control, table of contents, team, scope, limitations, timeline, disclaimer), Executive Summary, Findings, Appendices.
- Executive summary: "This is like the elevator pitch of the report". "Focus on the business impact and leave out technical details for now."
- Findings summary: "A list of the findings with their risk level. A table can be used for ease of use by both teams." The example table has three columns: Ref. ID, Title, Risk Level.
- Per finding: "Reference ID, which can be used for communication between parties and for cross-references across the report"; title; likelihood; impact; risk ("Some suggested values are: Informational, Low, Medium, High, and Critical"); description; remediation steps; additional resources.
- Bar for each finding: "Always ensure that your descriptions provide enough information for the engineer reading this report to take action based on it."
- Re-tests: "you might create a subsection that summarizes findings of the previous test, the updated status of previously identified vulnerabilities, and any cross-references with the current test."
- The guide calls itself "only suggestions about one possible approach to reporting".

**PTES, Reporting** (read from a web-archive copy; the live site timed out) [S19].

- "The report is broken down into two (2) major sections in order to communicate the objectives, methods, and results of the testing conducted to various audiences."
- Executive summary parts: Background, Overall Posture, Risk Ranking/Profile, General Findings, Recommendation Summary, Strategic Roadmap.
- General findings are "a synopsis of the issues found during the penetration test in a basic and statistical format."
- The technical report "will describe in detail the scope, information, attack path, impact and remediation suggestions of the test."

**NIST SP 800-115** [S20].

- "Upon completion of analysis, a report should be generated that identifies system, network, and organizational vulnerabilities and their recommended mitigation actions."
- "Internal reports should include test methodology, test results, analysis, and POA&M." A plan of action "will ensure that individual vulnerabilities are addressed with specific, measurable, attainable, realistic, and tangible actions."
- It gives no per-finding template.

**Inverted pyramid** [S21].

- "Start content with the most important piece of information so readers can get the main point, regardless of how much they read."
- "Frontload all elements of content with important information. ... The first sentence of every paragraph should be the most important."
- BLUF ("bottom line up front") as a named rule in a military writing regulation: **unverified**. I could not fetch the regulation text.

**Plain-language guidance** [S22]: "Use lists for easy scanning." "Where appropriate, use tables to make complex relationships clear."

**Postmortem template (Google SRE book example)** [S23].

- The header is a fixed field list in this order: Date, Authors, Status, Summary, Impact, Root Causes, Trigger, Resolution, Detection, Action Items, Lessons Learned, Timeline.
- Status and a one-sentence Summary come before any narrative. The Timeline is last.
- Action items are a table with fixed columns: Action Item, Type, Owner, Bug (with a DONE or TODO state).

### F. Length, tables, caps, alert fatigue

**Tricorder (Sadowski et al.)** [S24].

- "We define an effective false positive as any report from the tool where a user chooses not to take action to resolve the report."
- Criteria for a new check: "1) The warning should be easy to understand and the fix should be clear. The problem should be obvious and actionable when pointed out." "2) The warning should have very few false positives. Developers should feel that we are pointing out an actual issue at least 90% of the time."
- Frequency: "if a warning occurs too frequently, it's likely that it's not causing any real problems. We don't want to overwhelm people with too many warnings."
- Scope: "we only display results for most analyses on changed lines by default; this keeps analysis results relevant to the code review at hand."

**"Lessons from building static analysis tools at Google"** (read from a web-archive copy; the publisher's site returned 403) [S25].

- Why warnings are ignored: "Not integrated ... Not actionable ... Not trustworthy ... Not manifest in practice ... Too expensive to fix ... Warnings not understood."
- "analysis results shown during code review are allowed to include up to 10% effective false positives."
- A review-time check should "Be understandable" and "Be actionable and easy to fix".
- "Code review is also a good context for reporting relatively less-important issues like stylistic problems or opportunities to simplify code."

**What I did not find.** No primary source states a maximum number of findings, a maximum report length, or a measured advantage of tables over prose for review reports. The nearest evidence is qualitative: the "too many warnings" sentence in [S24], the plain-language guidance in [S22], and the falling share of useful comments on larger changes in [S16]. Numeric caps are **unverified** as evidence and appear below only as my recommendation.

## Recommendation

Everything in this section is my recommendation. Each rule names the finding it rests on.

### 1. Header block

Fixed fields, fixed order, at most 6 lines after the title. No prose.

```markdown
# Review: <subject, ≤ 60 chars> — <VERDICT>

- Verdict: <MERGE | FIX THEN MERGE | DO NOT MERGE> — <reason, ≤ 100 chars>
- Findings: <n> critical · <n> major · <n> minor · <n> nit group (new <n> · pre-existing <n>)
- Decisions needed: <n> (<Q ids>)
- Reviewed: <base>..<head> · <n> commits · <n> files · +<added>/−<deleted> · spec: <id or none>
- Checks: <name> <PASS | FAIL | NOT RUN | DEFERRED> (<count>) · <name> <state> · ...
```

- The verdict is derived, not chosen: DO NOT MERGE if any new critical; FIX THEN MERGE if any new major or any open question that blocks merge; otherwise MERGE.
- Every check that could have run is listed with its state. A check that did not run says NOT RUN. Silence is not a pass.
- Basis: decision first [S21], [S23]; counts as a synopsis [S19]; blocking by severity rule [S11].

### 2. Severity scale, origin, confidence

| Severity | One-line definition | Blocks merge |
|---|---|---|
| critical | Data loss, security hole, or a core path broken in normal use | yes |
| major | Wrong behaviour or an unmet requirement in a realistic scenario | yes |
| minor | Real defect or risk with limited effect or an easy workaround | no (fix or ticket) |
| nit | Style, naming or preference; no behaviour change | never |

- **Origin** (separate attribute): `new` (introduced or made reachable by this change) or `pre-existing` (present on the base). Only `new` findings affect the verdict. Basis: `baselineState` [S8], changed-lines display [S11], [S24], unrelated-code comments rated not useful [S16].
- **Confidence** (separate attribute): `verified` (reproduced, or confirmed by reading the code path, or by a command whose output is cited) or `unverified` (plausible, not confirmed). An unverified finding cannot be critical or major: verify it, or raise it as a question. Basis: false positives are the main "not useful" class [S16]; the 10% bound [S24], [S25]; rule precision as its own field [S9].
- Severity states impact only. Whether to fix now is the blocking rule plus the owner's decision. Basis: severity is not risk [S5]; severity versus priority [S13].

### 3. Per-finding schema

Fixed field order. Each field is one line unless a limit says otherwise.

```markdown
### <ID> · <severity> · <origin> · <confidence> — <problem> in <location>
- Where: <path>:<line> (<symbol>)
- What: <observed behaviour, ≤ 2 sentences>
- Why: <failure scenario or impact, ≤ 2 sentences>
- Fix: <one imperative line>
- Evidence: <command and result, or "read <path>:<line>">
- Refs: <spec clause, rule id, link>
```

| Field | Mandatory | Limit |
|---|---|---|
| ID (`F-01`, `N-01`, `Q1`) | yes | stable across re-reviews |
| severity, origin, confidence | yes | one value each from section 2 |
| Title: problem + location | yes | ≤ 80 chars, no trailing period |
| Where | yes | one primary location; more only if the fix needs all of them |
| What | yes | ≤ 2 sentences, observed behaviour only |
| Why | yes | ≤ 2 sentences, a concrete failure scenario |
| Fix | yes | 1 line |
| Evidence | yes for critical and major; optional below | 1 line plus an optional code block of ≤ 10 lines |
| Refs | no | 1 line |

- Basis: the title template and its length [S1], [S2], [S6]; the four message contents (location, condition, risk, responses) [S8]; one location per result [S8]; per-finding fields [S18]; observed behaviour and reproduction are the most used items [S12]; pair an issue with a suggestion [S15].

### 4. Section order

1. **Header** (section 1).
2. **Decisions needed** — one entry per question, fixed schema below. If none, the section is the single line "None."
3. **Findings** — one table, one row per finding: ID, Sev, Origin, Conf, Finding, Where.
4. **Details** — one block per critical, major and minor finding in table order, then one grouped nit entry.
5. **Checked and clean** — one line per area examined with no finding, naming what was checked.
6. **Dropped claims** — counts only: raised, refuted, by category. No detail.
7. **Follow-up** — a checklist of manual actions, each with its command.

Question schema:

```markdown
### <Q id> — <question, one sentence ending in "?">
- Options: A) <option> · B) <option>
- Default: <letter> — <reason, ≤ 1 line>
- Blocks: <finding ids, "merge", or "nothing">
```

- Basis: summary, then table, then details [S18], [S19]; "if you are not sure if a problem exists or not, consider leaving a question" [S15]; action items as a fixed table or checklist [S23]; absent information is the main cause of delay, so clean areas and unrun checks are stated [S12].

### 5. Rules

- **Not in the report:** the story of how the review was done; who or what produced each finding; restated diff content; praise; the same list twice (the table and the details are the only repetition, and the table holds no text beyond the title); hedging adverbs in place of the confidence field.
- **One concern per finding.** A bullet that needs "and also" is two findings.
- **Ordering:** severity (critical first), then `new` before `pre-existing`, then path. The table and the details use the same order.
- **Nits:** at most one nit entry per report, at most 5 bullets, each `path:line — change`. More than 5 becomes "+N more of the same kind". Nits never appear in the header reason.
- **ID stability:** an id is assigned once and never reused or renumbered. Identity is class of problem + file + symbol, not line number. On a re-review, add a Status column (`open`, `fixed`, `wontfix`, `new`) and keep fixed findings as one table row with no details block.
- **Length:** header ≤ 6 lines; a report with up to 10 findings ≤ 120 lines. Past 10 non-nit findings, the details cover critical and major only, and minor findings stay as table rows.
- **Empty sections stay**, with the single word "None.", so the shape never changes.
- Basis: identity resistant to line changes [S8], [S9]; re-test status [S18]; non-blocking nits [S14], [S15]; praise and questions rated not useful by authors [S16]; "too many warnings" [S24]. The numeric limits (5, 10, 120, 80) are mine and have no sourced basis.

### 6. Filled-in example (invented todo-list web app)

```markdown
# Review: due-date reminders — FIX THEN MERGE

- Verdict: FIX THEN MERGE — F-01 blocks; Q1 must be answered before F-02 can be fixed
- Findings: 0 critical · 1 major · 2 minor · 1 nit group (new 3 · pre-existing 1)
- Decisions needed: 1 (Q1)
- Reviewed: main..feat/reminders · 6 commits · 9 files · +412/−38 · spec: reminders v2
- Checks: tests PASS (184) · lint PASS · types PASS · browser NOT RUN

## Decisions needed

### Q1 — Should a reminder still fire when the task was completed after scheduling?
- Options: A) cancel the reminder on completion · B) send it anyway
- Default: A — the spec says "remind about open tasks"
- Blocks: F-02

## Findings

| ID | Sev | Origin | Conf | Finding | Where |
|---|---|---|---|---|---|
| F-01 | major | new | verified | Reminder time saved in server local time, not UTC | app/reminders/schedule.py:42 |
| F-02 | minor | new | verified | Completed tasks still get reminders | app/reminders/worker.py:88 |
| F-03 | minor | pre-existing | unverified | Task title length not checked on the edit endpoint | app/tasks/api.py:131 |
| N-01 | nit | new | verified | 3 naming and comment nits | 3 files |

## Details

### F-01 · major · new · verified — Reminder time saved in server local time in schedule.py
- Where: app/reminders/schedule.py:42 (`next_fire_at`)
- What: `datetime.now()` is stored without a timezone. The worker compares it with UTC.
- Why: users outside the server's zone get reminders hours off. A 09:00 reminder for a UTC+9 user fires at 18:00.
- Fix: build the timestamp with `datetime.now(timezone.utc)` and add a test with a non-UTC user.
- Evidence: `TZ=Asia/Tokyo pytest tests/reminders/test_schedule.py -k tz` fails with a 9 h offset.
- Refs: spec reminders v2, clause 3.1

### F-02 · minor · new · verified — Completed tasks still get reminders in worker.py
- Where: app/reminders/worker.py:88 (`send_due`)
- What: the query selects reminders by time only and does not join on task status.
- Why: a user who finishes a task early still gets a reminder for it.
- Fix: filter on `task.completed_at IS NULL`, pending Q1.
- Evidence: read app/reminders/worker.py:80–95; no test covers completed tasks.

### F-03 · minor · pre-existing · unverified — Task title length not checked on the edit endpoint
- Where: app/tasks/api.py:131 (`update_task`)
- What: the create endpoint limits titles to 200 characters; the edit endpoint appears not to.
- Why: an over-long title would overflow the reminder email subject added by this change.
- Fix: reuse the create validator in `update_task`; open a ticket.

### N-01 · nit · new · verified — 3 naming and comment nits
- app/reminders/schedule.py:17 — rename `d` to `due_at`
- app/reminders/worker.py:54 — remove the commented-out retry block
- tests/reminders/test_worker.py:9 — fixture name `rem` should be `reminder`

## Checked and clean

- Authorisation: every reminder endpoint checks task ownership (app/reminders/api.py:20–61).
- Migration: `0007_add_reminder` is reversible and does not rewrite the tasks table.
- Tests: the new tests fail when schedule.py is reverted, so they exercise the change.

## Dropped claims

- 4 raised, 4 refuted on verification (2 correctness, 1 security, 1 tests).

## Follow-up

- [ ] Answer Q1.
- [ ] Fix F-01, then run `pytest tests/reminders -q`.
- [ ] Run the browser test for the reminder form: `make e2e SPEC=reminders`.
- [ ] Open a ticket for F-03.
```

## Not verified

- IEEE 1044 and ISO/IEC/IEEE 29119-3 defect report fields: paywalled, not read.
- ISTQB severity and priority wording in the current online glossary: quotes are from an archived version 3 PDF.
- BLUF as a named rule in a military writing regulation: the regulation text could not be fetched.
- GitHub guidance on the wording of an advisory's title and description: not on the page fetched. The repository-advisory form's own field list was not read.
- SARIF `suppressions` definition text: the property is confirmed to exist; its wording is not quoted.
- Any numeric cap on findings, nits or report length, and any measured advantage of tables over prose for review reports: no primary source found.
- Two sources were read from web-archive copies, not the live pages: [S19] and [S25]. [S13] is also an archive copy.
- The Bosu et al. quotes are reassembled from two-column PDF text.
- Conventional Comments is a convention with no effect data.

### Text in fetched pages addressed to an automated reader

No fetched page contained instructions addressed to an AI agent. Two things were observed and not acted on:

- The GitHub documentation pages carry interface buttons labelled "Copy markdown", "Use with any LLM" and "Ask Copilot". These are page controls, not instructions.
- The Conventional Comments page says comments "are also parseable by machines". This is a description of the format.

## Sources

- [S1] CVE Record Format JSON schema — https://raw.githubusercontent.com/CVEProject/cve-schema/main/schema/CVE_Record_Format.json
- [S2] CVE "Key Details Phrasing" guide (PDF) — https://www.cve.org/Resources/General/Key-Details-Phrasing.pdf
- [S3] About CWE — https://cwe.mitre.org/about/index.html
- [S4] CVSS v4.0 Specification Document — https://www.first.org/cvss/v4.0/specification-document
- [S5] CVSS v4.0 User Guide — https://www.first.org/cvss/v4.0/user-guide
- [S6] Open Source Vulnerability format — https://ossf.github.io/osv-schema/
- [S7] Best practices for writing repository security advisories — https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/best-practices-for-writing-repository-security-advisories
- [S8] SARIF Version 2.1.0, OASIS Standard — https://docs.oasis-open.org/sarif/sarif/v2.1.0/os/sarif-v2.1.0-os.html
- [S9] SARIF support for code scanning — https://docs.github.com/en/code-security/code-scanning/integrating-with-code-scanning/sarif-support-for-code-scanning
- [S10] About code scanning alerts — https://docs.github.com/en/code-security/code-scanning/managing-code-scanning-alerts/about-code-scanning-alerts
- [S11] Triaging code scanning alerts in pull requests — https://docs.github.com/en/code-security/code-scanning/managing-code-scanning-alerts/triaging-code-scanning-alerts-in-pull-requests
- [S12] Bettenburg et al., "What makes a good bug report?", FSE 2008 (PDF) — https://thomas-zimmermann.com/publications/files/bettenburg-fse-2008.pdf
- [S13] Standard Glossary of Terms used in Software Testing, version 3 (archived PDF) — https://web.archive.org/web/2023if_/https://astqb.org/assets/documents/Glossary-of-Software-Testing-Terms-v3.pdf
- [S14] How to write code review comments — https://google.github.io/eng-practices/review/reviewer/comments.html
- [S15] Conventional Comments — https://conventionalcomments.org/
- [S16] Bosu, Greiler, Bird, "Characteristics of useful code reviews: an empirical study at Microsoft", MSR 2015 (PDF) — https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/bosu2015useful.pdf
- [S17] Bacchelli, Bird, "Expectations, outcomes, and challenges of modern code review", ICSE 2013 (PDF) — https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/ICSE202013-codereview.pdf
- [S18] OWASP Web Security Testing Guide v4.2, Reporting — https://owasp.org/www-project-web-security-testing-guide/v42/5-Reporting/
- [S19] Penetration Testing Execution Standard, Reporting (archived) — https://web.archive.org/web/2024/http://www.pentest-standard.org/index.php/Reporting
- [S20] NIST SP 800-115, Technical Guide to Information Security Testing and Assessment (PDF) — https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-115.pdf
- [S21] Inverted Pyramid: Writing for Comprehension — https://www.nngroup.com/articles/inverted-pyramid/
- [S22] Plain language guide, design — https://digital.gov/guides/plain-language/design/
- [S23] Example postmortem, Site Reliability Engineering book — https://sre.google/sre-book/example-postmortem/
- [S24] Sadowski et al., "Tricorder: Building a Program Analysis Ecosystem", ICSE 2015 (PDF) — https://static.googleusercontent.com/media/research.google.com/en//pubs/archive/43322.pdf
- [S25] Sadowski et al., "Lessons from building static analysis tools at Google", CACM 2018 (archived) — https://web.archive.org/web/2023/https://cacm.acm.org/magazines/2018/4/226371-lessons-from-building-static-analysis-tools-at-google/fulltext
