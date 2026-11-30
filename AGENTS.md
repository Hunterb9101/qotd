# Guidance
- NEVER adjust the `tests/guardrails` directory without explicit approval.
- Use the terms in [docs/DEFINITIONS.md](docs/DEFINITIONS.md) for new QOTD
  documentation and implementation. Existing code and documentation may still
  use inconsistent or legacy terminology. Update terms when adjusting those sections of code.

## Architecture

- `qotd/usecases/` is organized by feature (`publication/`, `scoring/`,
  `organizer_instructions/`, `history/`, `outbound/`). Add new behavior to the
  feature that owns it, or add a feature package; do not add flat modules.
- A feature's `api.py` is its only public contract. Everything else in the
  feature is a private `_module`; import another feature only through its
  `api`, and export from `api.py` only what a caller outside the feature uses.
- Ports live in `qotd/usecases/ports.py`. Use cases depend on ports, never on
  adapters, and never hold credentials or call a provider directly.
- `qotd/cli.py` is the composition root: it alone constructs concrete adapters
  in `qotd/external/` and injects them. Adapters depend only on `ports`.
- Layers run `cli > external > usecases > presentation > domain`; a lower layer
  never imports a higher one. Features must not depend on each other cyclically.
- `tests/guardrails/` enforces these rules with the import-linter contracts in
  `pyproject.toml` (run `lint-imports`). Do not add `ignore_imports`, contract
  exceptions, or re-export shims to make an import pass without review.

## Behavior Specifications

- Define or update a behavior specification in `behaviors/` before changing a
  user-visible or operational behavior. Prefer a Gherkin `.feature` file; use
  Markdown only when Gherkin would obscure the behavior.
- A Markdown behavior specification must state the context, triggering event,
  expected outcome, and relevant boundary or exception. Keep either format
  focused on observable behavior rather than implementation steps.
- Add or update deterministic acceptance coverage for the specified behavior
  when it can be exercised without live credentials or provider access.
- Do not create ADRs or PRDs. Use Git history to understand prior decisions and
  behavior changes.

## Code Review Rules

- Review changes primarily for architecture, contracts, and functionality.
- Treat a behavior specification and its acceptance coverage as the source of
  intent for a behavior change. Flag a changed contract that lacks either a
  corresponding behavior specification or appropriate coverage.
- Flag unnecessary abstractions, configuration, dependencies, persistence, or
  extensibility that no specified behavior requires. Do not request design
  patterns or future-proofing without a demonstrated need.
- Do not treat formatting, naming preference, or a documentation-only rewrite
  as a review finding unless it changes a contract or creates a concrete risk.
