---
name: openlog
description: |-
  Start or resume per-module development work — browse the category tree and resolve modules by ID, path or alias under the project root's `OpenLog/`, quickly pick up an existing module's latest progress, or scaffold a fresh module's documentation (architecture / dev log / current stage). When a task wraps up, automatically maintain these three documents so the next session or agent can re-enter with minimal tokens.
  Trigger conditions: user types `/openlog`, or says things like "start working on module X", "pick up module X", "which module are we doing", "kick off module work", "write a dev-log entry for this module" — any module-level start / wrap-up signal in a large project.
---

# OpenLog — Modular Development Workflow

OpenLog is a lightweight "per-module development journal" mechanism. It pins each module's **architecture, dev log, and current breakpoint** into three fixed files under `OpenLog/<Module>/`, so any handoff target (human or agent) can rebuild the context in under 1k tokens.

**Core goal**: stable, replayable, low-token.

> **Tool legend (cross-agent portable)**: tool names below are Claude Code's; substitute equivalents in other agents (Codex etc.)—
> - `AskUserQuestion` = any "offer options, let the user pick" capability; **if absent, just ask in plain text**
> - `Read ... limit: N` = a file reader's "first N lines only" capability; **if unsupported, use `head -N <file>`**
> - `test -f` / `stat` / `wc` / `date` etc. = standard shell commands, universal to any Bash-capable agent

---

## Data layout (project root)

```
OpenLog/
├── INDEX.md                          # Module catalogue + cross-module collaboration rules
├── CONVENTIONS.md                    # Optional: cross-cutting engineering conventions (asmdef / test templates / naming...)
├── <ModuleA>/
│   ├── ARCHITECTURE.md               # Module architecture (contract-owner declaration)
│   ├── DEV_LOG.md                    # Dev log (reverse chronological, newest on top) — history of completed actions
│   ├── DEV_LOG.archive/              # Auto-archive (only when DEV_LOG > 500 lines)
│   │   └── YYYY-MM.md
│   ├── CURRENT.md                    # Current breakpoint (< 30 lines; includes external-request inbox) — long-term stage view
│   └── HANDOFF.md                    # Optional, one-shot: end-of-session "scene snapshot" (incomplete / validation / review needed)
└── <ModuleB>/...
```

**Semantics** (don't mix):
- **Three time scopes**: DEV_LOG = history (persistent) / CURRENT = long-term stage / HANDOFF = end-of-session scene (one-shot, deleted on pickup)
- **Two convention sets**: INDEX-top "Cross-module collaboration rules" govern inter-module contracts / CONVENTIONS govern intra-module tech practices (optional)

`OpenLog/` follows the project's git repository, so teams / multiple worktrees / different agents share the same journal.

---

## Startup phase (the most token-efficient entry)

### Resolve and browse

Run with Python 3.9+ from the target project root. Here `ol` stands for `python3 "<skill directory>/scripts/openlog.py"`, relative to the real SKILL.md file (resolve symlinks). Use `ol --root "<project>" <command>` to select another project. Its data lives under its own `OpenLog/`.

1. On first use, run `ol init --lang en` to create the index from the bundled template. Use an existing index directly. Read the project preamble with `ol rules` before pickup. Read a referenced CONVENTIONS.md when creating a foundational submodule, changing a cross-module contract, or explicitly asked to follow project conventions.
2. For a module hint, run `ol find "<query>"`. Resolution order is stable ID, full display path, segment-aligned path suffix, exact name or alias, then substring in ID, name, aliases or purpose. Separate path segments with `/` and use a leading `/` to anchor at the root. Matching is case-insensitive. Register bilingual synonyms as aliases.
3. On a unique module match, follow the requested pickup, status or handoff branch. Use the returned original ID for every `<Module>` below and the returned `directory` for its files. On ambiguity, show full candidate paths and IDs for selection. On a miss, allow a new search, browse or creation.
4. For plain `/openlog`, list roots with `ol browse`. Use `ol browse "<query>"` for direct children and append `--recursive` for a subtree. Both modules and categories can have children. Picking up a module opens its own dossier. Selecting a category lists its children.

### Maintain the tree

`INDEX.md` is the catalogue. Each node has a globally unique ID, parent ID (empty for roots), type, display name, aliases, purpose and status. Categories need only an index row. Module dossiers stay at `OpenLog/<ID>/`. Display names are unique among siblings and can repeat on different branches.

- Create a category with `ol add category gameplay --name Gameplay --purpose "Gameplay modules"`.
- Rename or move a subtree with `ol edit Combat --name Battle --parent gameplay`. Use `--parent ""` to return it to the root. Only the node's index row needs changing.
- Replace the alias list with `ol edit Damage --alias Hits --alias 算伤`. Repeat the flag for each alias.
- Run `ol check` after manual edits to validate unique IDs, existing parents, acyclicity and unique sibling names. Legacy Chinese and English three-column tables are read as root modules with their original names as IDs and display names. Reads preserve the file. Root additions and status changes stay in the old format when representable. The first edit requiring tree metadata expands the table.

### Follow the requested action

#### Branch A: Pick up an existing module

Read files in this **strict order** — **do not parallelise, do not read whole files**:

1. **First check whether `OpenLog/<Module>/HANDOFF.md` exists** (Bash `test -f`)
   - **Exists** → read it in full (usually < 30 lines). This is the **scene where the last session stopped**, newer than CURRENT, highest priority.
   - **Doesn't exist** → skip; proceed to standard handoff.
2. `Read OpenLog/<Module>/ARCHITECTURE.md` (full, usually 1-2 KB)
3. `Read OpenLog/<Module>/DEV_LOG.md`, **first 40 lines only** (use Read's `limit: 40`) — covers the most recent ~5 entries
4. `Read OpenLog/<Module>/CURRENT.md` (full, fixed < 30 lines)

**Architecture-drift check** (lightweight, optional):

- Use Bash `stat -f "%m" OpenLog/<Module>/ARCHITECTURE.md` (macOS) or `stat -c %Y ...` (Linux) to get ARCHITECTURE's mtime.
- If > 30 days old AND the DEV_LOG head you just read shows ≥ 5 log entries newer than that mtime (compare entry timestamps to mtime), append to the handoff summary:

  > ⚠️ ARCHITECTURE hasn't been updated for N days, with M new log entries since — consider reviewing the architecture doc.

- Don't force the update; just hint.

Then output the **handoff summary** (with an extra section when HANDOFF exists):

> **Module purpose**: <one line>
> **Recent progress**: <synthesised from the 1-2 newest log entries>
> **Current breakpoint / next step**: <synthesised from CURRENT's "In Progress" + "Next">
> [⚠️ drift hint, optional]
>
> 🔴 **Open handoff** (YYYY-MM-DD, left in HANDOFF.md) — only output this block when the file exists:
> - Session goal: <verbatim from HANDOFF "Session goal">
> - Incomplete: N items (<list briefly>)
> - Needs review: M items (<list briefly>)
> - Validation: <one-line summary>
>
> **Closing handoff**: any wrap-up trigger ("done" / "finished" / `/openlog commit` etc.) runs wrap-up step 0, which proactively asks "should I close the handoff too?" — no need to remember a specific phrase.

Then execute the user's instruction. **Important**: if the user pivots to something else, **don't** silently delete HANDOFF.md — the next wrap-up's step 0 handles it.

#### Branch B: Create a new module

Determine the stable ID, display name, one-line purpose and optional parent from the request. Resolve a supplied parent to its ID first. Default to the root. For example:

```bash
ol add module Damage --name "Damage Calculation" --parent Combat --alias Hits --purpose "Calculate final damage"
```

The command validates the index, scaffolds the three files and registers the module. It preserves an existing complete dossier and reports a conflict on an incomplete directory. Confirm the returned ID.

#### Branch C: Change module status (pause / done / resume)

Resolve the module, then run `ol edit "<ID>" --status paused` (choices: `active`, `paused`, `done`). Record the transition at the top of its DEV_LOG. On completion, optionally turn CURRENT into a final delivery summary. Status applies only to the selected module.

#### Branch D: Leave a handoff (create / overwrite HANDOFF.md)

**Trigger phrases** (**must** be user-explicit — never proactively suggest this):
- "leave a handoff" / "write a handoff" / "leave handoff notes"
- "for the next agent..." / "things to watch out for next time..."
- User types `/openlog handoff`

Steps:
1. Use `AskUserQuestion` or a single conversational pass to collect 6 fields (if all info is already in the current conversation, organise it directly — don't re-ask):
   - **Session goal** (one line)
   - **Files changed** (list: path + one-line description)
   - **Key implementation** (decision points, 2-5 items)
   - **Validation status** (ran / didn't run / known failures)
   - **Incomplete** (`[ ]` checkbox list)
   - **Needs review** (flags for the next agent's attention)
2. Write to `OpenLog/<Module>/HANDOFF.md` using the template in the file-templates section (**overwrites** any existing file — a module has at most one open handoff. If you find one already there that hasn't been closed, warn: "An open HANDOFF exists. Overwriting will lose the previous content. Confirm?")
3. **Also** run the standard wrap-up flow (DEV_LOG append + CURRENT update) — handoff supplements wrap-up, doesn't replace it
4. Output confirmation: "Handoff written to HANDOFF.md. Next agent picking up `<Module>` will read it first."

#### Branch E: Close handoff (delete HANDOFF.md + absorb info)

**Trigger phrases**:
- "handoff done" / "handoff closed" / "scene cleared"
- "those handoff items are resolved"
- "delete the handoff"
- User types `/openlog handoff close`

Steps:
1. Read `OpenLog/<Module>/HANDOFF.md` (if absent, tell the user "no open handoff for this module" and stop)
2. **Absorb the key info** — for each item in handoff, decide where it lands:
   - **Incomplete items now completed** → append to current DEV_LOG entry's "linked" field (or add a new DEV_LOG entry)
   - **Incomplete items still incomplete** → move into CURRENT's "In Progress" or "Next"
   - **Review items approved + landing as an interface/contract change** → write into ARCHITECTURE's "Key Interfaces"
   - **Review items rejected** → write a line in the current DEV_LOG entry: "Review decision: no change, reason: <...>"
   - **Validation ❌ known failures still unfixed** → write into CURRENT's "Known Issues / TODO"
3. **Delete HANDOFF.md**
4. Output confirmation: "Handoff closed; N items absorbed into DEV_LOG / CURRENT / ARCHITECTURE."

**Critical**: step 2 must finish before step 3 — deleting straight away loses info. If you're unsure where something belongs, ask the user instead of guessing.

---

## Wrap-up phase (maintain documents after a task)

### Trigger gate (important: avoid over-triggering)

**Only** execute wrap-up if the user's instruction is one of:

- Explicit completion signal: "done", "finished", "all good", "ok that's it", "wrap it up"
- Explicit log signal: "wrap up", "log it", "archive this", "record this"
- Explicit transition signal: "next task", "switch modules", "next one"
- Explicit commit signal: "commit it", "update the log"
- User types `/openlog commit` or `/openlog wrapup`

**Forbidden**: triggering wrap-up just because "files were changed" or "a chunk of work seems done". **Wrap-up must be confirmed by the user's linguistic signal**, otherwise you pollute the log.

### Wrap-up steps

Execute in order:

#### 0. Pre-check: HANDOFF.md (mandatory, before any other step)

`test -f OpenLog/<Module>/HANDOFF.md`:
- **Doesn't exist** → skip, go to step 1
- **Exists** → ask user: "An open HANDOFF.md detected. Close it together with this wrap-up?"
  - Yes → run branch E in full (read → absorb → delete), then continue steps 1-5; if step 1-3 changes overlap with absorbed content, **merge writes** to avoid duplicates
  - No → continue steps 1-5, append at end: `⚠️ HANDOFF.md is still open; remember to close it later`

**Why this step**: "done" / "finished" are natural wrap-up phrases, but they may also mean "handoff done too" — must ask proactively, never let handoff be silently forgotten.

#### 1. Prepend a DEV_LOG.md entry (mandatory)

Insert at the **top** of the file (right after the `# <Module> Dev Log` title):

```markdown
## YYYY-MM-DD HH:MM — <one-line change summary>
- <key change 1>
- Changed: `<path/to/file>:<line>` (one line per file)
- Linked: CURRENT item "<X>" resolved / new blocker "<Y>" added
```

Use local time (e.g. `date "+%Y-%m-%d %H:%M"`). Keep summary ≤ 60 chars.

**Where to log a cross-module change** (when one task touched files in multiple modules):
- Pick the **primary module** (the task's originating / main module) for the full DEV_LOG entry
- Other affected modules: **leave a one-line reference only** in their DEV_LOG (e.g. `- YYYY-MM-DD affected by Combat change, see Combat DEV_LOG same-day entry`), don't copy the full text
- Avoid double-booking the same change across multiple DEV_LOGs — the reference is the single source, the primary entry is canonical

**Concurrency note**: if the project uses git with remote collaborators, remind the user: "When multiple worktrees / agents are active, run `git pull --rebase` before writing to avoid conflicts in OpenLog/." Don't auto-pull — let the user decide.

#### 2. Update CURRENT.md (mandatory)

- Move completed "In Progress" items to "Done" or delete (keep Done ≤ 5)
- New blockers → write into "Known Issues / TODO"
- Refresh the top "Last updated" timestamp
- **Keep total < 30 lines**. Over the limit → push stale "Done" rows into the DEV_LOG "Linked" field, or delete.

#### 3. Update ARCHITECTURE.md (only when structure changes)

**Only** if this task triggered one of:

- Added / removed / renamed a public interface (method, component, event) — these go into "Key Interfaces"
- Added / removed / renamed a module dependency (upstream or downstream)
- Added / removed / renamed a key file
- Landed a design decision worth recording ("why we did it this way", 1-3 lines)

**Pure implementation details don't pollute ARCHITECTURE.** This is the key token-saving rule.

**Contract inbox triage**: if during this task the module's CURRENT "External Requests (inbox)" had any newly accepted requests, transcribe them into Key Interfaces (ARCHITECTURE) and delete from inbox; for rejected ones, note the reason and delete; for deferred ones, move into "Known Issues / TODO". **Do not let inbox accumulate.**

#### 3.5. Append a new cross-cutting convention to CONVENTIONS.md (only if you actually distilled a reusable rule)

**Trigger conditions** (must all hold):
- This task revisited a project-specific practice (asmdef setup / test template / naming rule / directory shape) **back and forth with the user**
- The practice **will be reused in other modules** (not a one-off for this module)
- The user **explicitly confirmed** the rule should be recorded ("write this down" / "we'll always do it this way")

When triggered:
1. If `OpenLog/CONVENTIONS.md` doesn't exist, create it from the file-template section, and prepend a pointer line to `OpenLog/INDEX.md`: `> Engineering conventions (cross-cutting) see [CONVENTIONS.md](CONVENTIONS.md).`
2. Append a new rule at the bottom of CONVENTIONS.md (next C-number in sequence: C1 / C2 / ...), filling in: when to apply / when not / template / "applied to" list.
3. In this DEV_LOG entry, link with one line: "(distilled as CONVENTIONS C<N>)".

**Don't proactively try to manufacture this step** — most wrap-ups don't involve cross-cutting conventions and should skip it.

#### 4. Check DEV_LOG archive (only when file is large)

After writing, check DEV_LOG.md line count:

```bash
wc -l OpenLog/<Module>/DEV_LOG.md
```

If **> 500 lines**, archive:

1. Create `OpenLog/<Module>/DEV_LOG.archive/` if missing
2. Find all entries **> 90 days old** (by entry timestamp)
3. Group them by month, append to `DEV_LOG.archive/YYYY-MM.md` (merge with existing files in reverse chronological order)
4. Delete those entries from the main DEV_LOG.md
5. Keep a footer line in DEV_LOG.md: `> Older entries: [DEV_LOG.archive/](DEV_LOG.archive/)`

Archiving doesn't need to happen on every wrap-up — checking once every ~10 wrap-ups is fine.

#### 5. Do NOT update INDEX.md unless status changes

- Module → 🟡 paused (via branch C)
- Module → ✅ done (via branch C)
- Otherwise leave it.

---

## File templates (use when creating new modules)

### ARCHITECTURE.md

[ARCHITECTURE.md](assets/en/ARCHITECTURE.md)

**"Key Interfaces" is the contract-owner declaration**: anything here is open to all downstreams. The owner is responsible for "additive-only" stability; downstreams that want new interfaces should append a request to the owner's CURRENT "External Requests (inbox)" and wait for triage — **never edit this section directly.**

### DEV_LOG.md

[DEV_LOG.md](assets/en/DEV_LOG.md)

**Review-entry convention** (dual-agent cross-review / code review): prefix review entries with `[review]`, and record three things in the body—*what was reviewed / verdict / what changed*. Example:
```markdown
## 2026-06-11 10:30 — [review] Phase 7 AOE target filter
- Reviewed: TargetingResolver's AOE filter layer
- Verdict: uninitialized occupants with entityData==null get included, null-ref at resolution
- Changed: `TargetingResolver.cs:118` filters out invalid occupants
```

### CURRENT.md

[CURRENT.md](assets/en/CURRENT.md)

### HANDOFF.md (optional, one-shot — created by branch D, deleted by branch E)

```markdown
# <Module> Open Handoff

**Left at** YYYY-MM-DD HH:MM
**Left by**: <optional: agent name / user, for traceability>

## Session goal
<one line: what this session aimed to achieve>

## Files changed
- `<path/to/file>` — <one-line description>
- ...

## Key implementation
- <decision point 1, 1-2 lines>
- <decision point 2, 1-2 lines>

## Validation status
- ✅ Ran: <test name / description> (passed)
- ⏳ Didn't run: <untested items / Play Mode walk-through / etc.>
- ❌ Known failures: <describe if any; otherwise "none">

## Incomplete
- [ ] <unfinished item 1>
- [ ] <unfinished item 2>

## Needs review
- <flag for next agent's attention, 1-2 lines>
- <flag for next agent's attention, 1-2 lines>
```

**HANDOFF discipline**: one-shot (one open per module; new write overwrites — warn first); file < 30 lines; large explanations belong in ARCHITECTURE's "Design Decisions" with a reference from handoff.

### CONVENTIONS.md (optional — create only when the project needs cross-cutting tech rules)

```markdown
# OpenLog Engineering Conventions (cross-cutting)

> Cross-module engineering practices (distinct from INDEX's collaboration rules that govern inter-module contracts). Consult on demand; append new conventions here, INDEX only keeps a one-line pointer.

---

## C1. <Convention name, e.g. "Module asmdef + unit-test template">
**Established** YYYY-MM-DD, originated in `<first sub-module that landed it>`.

### When to apply
<Trigger scenarios, 1-3 lines>

### When NOT to apply / defer
<Counter-examples / high-cost scenarios, 1-3 lines>

### Template / steps / key disciplines
(Concrete content — may include code / config snippets / commands)

### Applied to
- `<module path>` — YYYY-MM-DD
- ...
```

Each convention gets one H2 with a sequential number (C1 / C2 / ...). **The content of each convention is project-specific** (language / engine / toolchain decided by the project); the template only standardises the shell structure.

---

## Forbidden behaviours (written down so we don't forget)

**Read limits**:
- ❌ Don't re-read the entire DEV_LOG (first 40 lines is the boundary); don't grep code to rebuild structure (ARCHITECTURE is source of truth — update it first if stale)
- ❌ Don't put scratch discussion / tech-stack filler (Unity / React / asmdef templates etc.) into ARCHITECTURE or SKILL.md — the former pollutes architecture, the latter pollutes the distributable skill; project-specific conventions belong in `CONVENTIONS.md`

**Write limits**:
- ❌ Don't trigger wrap-up or create HANDOFF proactively — both require explicit user phrasing; same goes for modifying others' contracts (file requests via their inbox instead)
- ❌ CURRENT ≤ 30 lines; inbox ≤ 5 unhandled items; no full code diffs in any doc (use `path:line` references)

**HANDOFF discipline**:
- ❌ HANDOFF is one-shot scene state; past ones must be closed (deleted); deletion without absorption = data loss (branch E step 2 must precede step 3)

---

## Expected token cost per invocation

| Operation | Baseline | Increment (when triggered) |
|-----------|----------|---------------------------|
| Pick up existing module | 700-1000 | +150-400 (HANDOFF) / +200-600 (conditional CONVENTIONS) |
| New module | 300 | — |
| Status change | 100 | — |
| Standard wrap-up | 150-400 | +50-150 (inbox triage) / +300-500 (append CONVENTIONS, rare) |
| Leave / close handoff | 200-500 | — |
| Archive (rare) | 500 | — |

If you exceed these budgets in practice, stop and check whether you violated a "forbidden behaviour".
