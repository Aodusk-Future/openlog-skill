# OpenLog Module Index

> Engineering conventions (cross-cutting) see [CONVENTIONS.md](CONVENTIONS.md) (optional; ignore if absent).

## Cross-module collaboration rules
1. A boundary = a named contract (interface / data shape); depend on the contract, not on the internals.
2. The more foundational (depended-upon) module owns the contract — keep it stable, prefer additive changes; downstreams write adapters and only file requests.
3. Contracts live in the owner's ARCHITECTURE → Key Interfaces; consumers cite them in their Dependencies. If mismatch is found, record a TODO locally first and discuss with the owner before changing the contract.
4. Filing cross-module requests: append to the owner's CURRENT "External Requests (inbox)" (with date + source module), but **never modify the other module's contract/decisions** — contracts only change when the owner triages them into their ARCHITECTURE.

| ID | Parent | Type | Name | Aliases | One-line definition | Status |
| --- | --- | --- | --- | --- | --- | --- |
