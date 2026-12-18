# Writes
Use only module directories confirmed by context. Preserve concurrent edits. Creating or deleting HANDOFF.md requires an explicit request or confirmation.

Use `ol write ID EVENT [--commit SHA] --base BASE` with the same event and original base. Send only changed fields via JSON stdin. current and architecture are full documents, entry is one new log record, handoff is the object below. The CLI rechecks under lock and replaces files individually. On errors reload and reconcile before retrying. Resolve upstream_changed/unmerged first. Require written to confirm success.

## Handoff
- Before normal wrap-up ask whether to close an existing handoff. Otherwise retain it and report it as open. On explicit closure or /openlog handoff close, absorb into this patch and pass --close-handoff after confirmation. Removal follows successful writes. Report absence. Move completed items and review outcomes to the log, unfinished work to current, failures to TODO, adopted contracts to architecture. Ask about unclear items. Merge overlaps with wrap-up.
- An explicit handoff request includes standard wrap-up. Warn and obtain confirmation before --replace-handoff. Required handoff.body lists goal, paths, decisions, validation, unfinished work and review requests. Optional strings are agent, environment, verified (tested version), verified_commit (tested SHA), deployed (status/environment/version), next_agent and milestone. Omit unknowns. Never infer tested or deployed versions from HEAD. Time and Git state are captured automatically.

## Standard wrap-up
1. Insert `## YYYY-MM-DD HH:MM — summary` (local time, ≤60 chars) below DEV_LOG.md title. Add 1–3 lines of changes, path:line, validation and linked progress. For commit mode include the returned full SHA. Prefix reviews with [Review] and include scope/verdict/fix. Write in full only in the primary module. Add one dated reference elsewhere.
2. Update CURRENT.md timestamp, goal, done (≤5), ongoing, next and blockers. Keep <30 lines. Only append dated requests with source to other modules' inboxes. Never change their contracts. Triage own inbox (≤5 pending). Move accepted items to interfaces, record rejection reasons, defer to TODO and remove processed requests.
3. Change ARCHITECTURE.md only for public interfaces, dependencies, key files or design rationale. Only on explicit confirmation add reusable project conventions to OpenLog/CONVENTIONS.md (ID, scope, exceptions, template, examples), link from INDEX preamble and cite ID in log. Leave INDEX alone unless metadata or status changes.
4. Above 500 DEV_LOG lines, merge entries older than 90 days into DEV_LOG.archive/YYYY-MM.md newest first. Verify before removing originals and leave an archive link. Never read full history for pickup. No full diffs in dossiers.
